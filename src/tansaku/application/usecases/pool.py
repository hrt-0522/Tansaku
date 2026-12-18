"""頼みごとを、仕事の数だけ一斉に流す（Issue #268・ADR 0067・0074・0075）。

- 同時に流す数は、仕事の数に合わせて増える。ただし始めは START まで
- AI の利用の上限に当たったら（LlmBusy）、同時に流す数を半分にし、少し待ってから同じ頼みを流し直す
- うまく流れたら、少しずつ数を戻す
- 使える枠が MAX_WAIT より先まで戻らないなら、止めて「何時から続きを作れるか」を知らせる（LlmExhausted）
- 頼み直しは TRIES 回まで。抜けを黙って出さない（落ちたら知らせる）
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, contextmanager, nullcontext
from typing import TypeVar

from tansaku.application.ports import LlmBusy

T = TypeVar("T")

START = 32  # 始めに同時に流す数の上限（多くのリポジトリで、1 段が 1 回の波で済む数）
WAIT = 20.0  # 込み合ったときに待つ秒（回を重ねるごとに伸ばす）
MAX_WAIT = 5 * 60  # 枠が戻るまでこれより長いなら止める
TRIES = 6
POLL = 1.0
STABLE = 10.0


class MemoryLimit:
    """ジョブ内で一度だけ圧力の変化を数える。AI の成功数とは独立。"""

    def __init__(self) -> None:
        self.limit = 4
        self._normal_since: float | None = None
        self._warning = False

    def sample(self, level: int | None, now: float) -> int:
        if level == 1:
            if self._normal_since is None:
                self._normal_since = now
            elif now - self._normal_since >= STABLE:
                self.limit = min(START, self.limit + 1)
                self._normal_since = now
        else:
            self._normal_since = None
            if level == 4:
                self.limit = 0
            elif level == 2:
                if self.limit and not self._warning:
                    self.limit = max(1, self.limit // 2)
            else:
                # 読めない間は、危険のまま永久に止まらないよう 1 件に絞る。
                self.limit = 1
        self._warning = level == 2
        return self.limit


def when_text(at: int, now: float | None = None) -> str:
    """枠が戻る時刻の書き方。今日なら「15:00 」、別の日なら「12/18（金）15:00 」（週の枠。Issue #277）。"""
    t = time.localtime(at)
    today = time.localtime(time.time() if now is None else now)
    clock = time.strftime("%H:%M", t)
    if (t.tm_year, t.tm_yday) == (today.tm_year, today.tm_yday):
        return f"{clock} "
    day = "月火水木金土日"[t.tm_wday]
    return f"{t.tm_mon}/{t.tm_mday}（{day}）{clock} "


class LlmExhausted(LlmBusy):
    """使える枠を使い切った（5 時間ごとの枠・週の枠）。resets_at から続きを作れる。"""

    def __init__(self, resets_at: int) -> None:
        super().__init__(
            f"AI の利用の上限に達しました。{when_text(resets_at)}から続きを作れます",
            resets_at=resets_at,
            exhausted=True,
        )


class Pool:
    def __init__(
        self,
        start: int = START,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        now: Callable[[], float] = time.time,
    ) -> None:
        self.start = max(1, start)
        self.limit = self.start
        self.lowest = self.start
        self._active = 0
        self._ok = 0
        self._cond = asyncio.Condition()
        self._sleep = sleep
        self._now = now
        self._stopped = False
        self._resume_at: int | None = None
        self._memory: int | None = None
        self._sending = 0
        self._waiting = 0
        self._retrying = 0
        self._pressure = "unsupported"
        self._memory_reduced = False
        self._ai_recovering = False
        self.on_change: Callable[[], None] | None = None

    def status(self) -> dict[str, int | str | None]:
        """観測専用。送信中の件数には、上限が下がる前に始めたものも含む。"""
        memory = self._memory
        limit = min(self.limit, memory) if memory is not None else self.limit
        if self._stopped or self._resume_at is not None:
            limit = 0
            reason = "ai"
        elif self._retrying and memory != 0:
            # 再試行の待ち時間は、端末側に空きがあっても続く。
            reason = "ai"
        elif memory is not None and memory <= self.limit and memory < self.start:
            if self._pressure != "normal":
                reason = "memory"
            else:
                reason = "recovering" if self._memory_reduced else "ramping_up"
        elif self.limit < self.start:
            reason = "recovering" if self._ai_recovering else "ai"
        else:
            reason = "capacity" if self._waiting else "no_waiting"
        return {
            "running": self._sending,
            "waiting": self._waiting,
            "limit": limit,
            "ai_limit": self.limit,
            "memory_limit": memory,
            "memory_pressure": self._pressure,
            "reason": reason,
        }

    def _publish(self) -> None:
        if self.on_change is not None:
            self.on_change()

    @contextmanager
    def _queued(self, *, retry: bool = False) -> Iterator[None]:
        self._waiting += 1
        self._retrying += int(retry)
        try:
            self._publish()
            yield
        finally:
            self._waiting -= 1
            self._retrying -= int(retry)
            self._publish()

    @asynccontextmanager
    async def monitor(
        self,
        read: Callable[[], int | None] | None,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> AsyncIterator[None]:
        if read is None:
            yield
            return

        memory = MemoryLimit()
        # Codex が既定のワーカーをすべて使っていても監視を続ける。
        worker = ThreadPoolExecutor(max_workers=1)
        loop = asyncio.get_running_loop()

        async def update() -> None:
            try:
                level = await loop.run_in_executor(worker, read)
            except Exception:  # noqa: BLE001 取得の失敗で監視を止めない
                level = None
            async with self._cond:
                previous = self._memory
                self._memory = memory.sample(level, clock())
                self._pressure = {1: "normal", 2: "warning", 4: "critical"}.get(
                    level or 0, "unknown"
                )
                if level != 1:
                    self._memory_reduced = True
                self._publish()
                if previous is not None and self._memory > previous:
                    self._cond.notify_all()

        async def watch() -> None:
            while True:
                await sleep(POLL)
                await update()

        try:
            await update()
            task = asyncio.create_task(watch())
            try:
                yield
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        finally:
            worker.shutdown(wait=False)
            self._memory = None
            self._pressure = "unsupported"
            self._memory_reduced = False

    @asynccontextmanager
    async def sending(self) -> AsyncIterator[None]:
        """全体像と、検証で同じ仕事の中から頼み直す場合も送信直前に確認する。"""
        if self._memory is None:
            self._sending += 1
            try:
                self._publish()
                yield
            finally:
                self._sending -= 1
                self._publish()
            return
        await self._acquire(sending=True)
        try:
            self._publish()
            yield
        finally:
            async with self._cond:
                self._sending -= 1
                self._cond.notify_all()
                self._publish()

    def _check_stopped(self) -> None:
        if self._stopped:
            if self._resume_at is not None:
                raise LlmExhausted(self._resume_at) from None
            raise LlmBusy("AI の利用の上限に達しました", exhausted=True) from None

    async def _acquire(self, *, sending: bool = False) -> None:
        # 仕事は検証を挟んで複数回送信することがある。縮小前に始めた仕事も
        # 次の送信では新しい上限を守る。仕事と送信の数は足し合わせない。
        def ready() -> bool:
            count = self._sending if sending else self._active
            return self._stopped or (
                count < self.limit and (self._memory is None or count < self._memory)
            )

        while True:
            async with self._cond:
                with nullcontext() if ready() else self._queued():
                    await self._cond.wait_for(ready)
                self._check_stopped()
                wait = self._resume_at - self._now() if self._resume_at else 0
                if wait <= 0:
                    self._resume_at = None
                    if sending:
                        self._sending += 1
                    else:
                        self._active += 1
                    return
            with self._queued(retry=True):
                await self._sleep(wait)

    async def run(self, fn: Callable[[], Awaitable[T]]) -> T:
        last: LlmBusy | None = None
        for attempt in range(TRIES):
            await self._acquire()
            try:
                got = await fn()
            except LlmBusy as e:
                last = e
                await self._release(busy=e)
                self._check_stopped()
                wait = WAIT * (attempt + 1)
                if e.resets_at is not None:
                    wait = max(wait, e.resets_at - self._now())
                with self._queued(retry=True):
                    await self._sleep(wait)
                continue
            except BaseException:
                await self._release()
                raise
            await self._release(success=True)
            return got
        assert last is not None
        raise last

    async def _release(self, *, busy: LlmBusy | None = None, success: bool = False) -> None:
        async with self._cond:
            self._active -= 1
            if busy:
                self._ai_recovering = False
                self.limit = max(1, self.limit // 2)
                self.lowest = min(self.lowest, self.limit)
                self._ok = 0
                # 実行中の仕事は保存まで進め、未開始の仕事と再試行を同時に止める。
                if busy.resets_at is not None:
                    self._resume_at = max(self._resume_at or 0, busy.resets_at)
                    if self._resume_at - self._now() > MAX_WAIT:
                        self._stopped = True
                elif busy.exhausted:
                    self._stopped = True
            elif success:
                self._ok += 1
                if self.limit < self.start and self._ok >= self.limit:
                    self.limit += 1
                    self._ai_recovering = True
                    self._ok = 0
            self._cond.notify_all()
            self._publish()
