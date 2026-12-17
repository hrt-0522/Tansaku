"""頼みごとを、仕事の数だけ一斉に流す（Issue #268・ADR 0067・0074）。

- 同時に流す数は、仕事の数に合わせて増える。ただし始めは START まで
- AI の利用の上限に当たったら（LlmBusy）、同時に流す数を半分にし、少し待ってから同じ頼みを流し直す
- うまく流れたら、少しずつ数を戻す
- 使える枠が MAX_WAIT より先まで戻らないなら、止めて「何時から続きを作れるか」を知らせる（LlmExhausted）
- 頼み直しは TRIES 回まで。抜けを黙って出さない（落ちたら知らせる）
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar

from tansaku.application.ports import LlmBusy

T = TypeVar("T")

START = 32  # 始めに同時に流す数の上限（多くのリポジトリで、1 段が 1 回の波で済む数）
WAIT = 20.0  # 込み合ったときに待つ秒（回を重ねるごとに伸ばす）
MAX_WAIT = 5 * 60  # 枠が戻るまでこれより長いなら止める
TRIES = 6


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

    def _check_stopped(self) -> None:
        if self._stopped:
            if self._resume_at is not None:
                raise LlmExhausted(self._resume_at) from None
            raise LlmBusy("AI の利用の上限に達しました", exhausted=True) from None

    async def _acquire(self) -> None:
        while True:
            async with self._cond:
                await self._cond.wait_for(lambda: self._stopped or self._active < self.limit)
                self._check_stopped()
                wait = self._resume_at - self._now() if self._resume_at else 0
                if wait <= 0:
                    self._resume_at = None
                    self._active += 1
                    return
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
                    self._ok = 0
            self._cond.notify_all()
