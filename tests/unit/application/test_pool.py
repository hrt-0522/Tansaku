"""仕事の数だけ一斉に頼み、利用の上限に当たったら絞る（Issue #268）。"""

import asyncio

import pytest

from tansaku.application.ports import LlmBusy, LlmFailed
from tansaku.application.usecases.pool import LlmExhausted, Pool


class Work:
    def __init__(self, busy: int = 0) -> None:
        self.now = 0
        self.most = 0
        self.busy = busy  # はじめの何回を「込み合い」で落とすか
        self.done = 0

    async def __call__(self) -> int:
        self.now += 1
        self.most = max(self.most, self.now)
        try:
            await asyncio.sleep(0.001)
            if self.busy > 0:
                self.busy -= 1
                raise LlmBusy("込み合い")
            self.done += 1
            return 1
        finally:
            self.now -= 1


async def _nap(_: float) -> None:
    await asyncio.sleep(0)


def _run(pool: Pool, work: Work, n: int) -> list[int]:
    async def go() -> list[int]:
        return list(await asyncio.gather(*(pool.run(work) for _ in range(n))))

    return asyncio.run(go())


def test_仕事の数だけ一斉に頼む_ただし始めの上限まで() -> None:
    w = Work()
    assert _run(Pool(start=16, sleep=_nap), w, 10) == [1] * 10
    assert w.most == 10
    w = Work()
    _run(Pool(start=4, sleep=_nap), w, 10)
    assert w.most == 4


def test_込み合ったら_数を半分にして頼み直し_全部そろえる() -> None:
    w = Work(busy=3)
    pool = Pool(start=8, sleep=_nap)
    assert _run(pool, w, 12) == [1] * 12
    assert w.done == 12
    assert pool.lowest < 8


def test_使える枠が先まで無ければ_止めて何時からかを知らせる() -> None:
    async def busy() -> int:
        raise LlmBusy("枠", resets_at=10_000)

    pool = Pool(start=2, sleep=_nap, now=lambda: 0.0)
    with pytest.raises(LlmExhausted) as e:
        asyncio.run(pool.run(busy))
    assert e.value.resets_at == 10_000
    assert isinstance(e.value, LlmFailed)


def test_込み合いが続いたら_決めた回数で止める() -> None:
    async def busy() -> int:
        raise LlmBusy("込み合い")

    with pytest.raises(LlmBusy):
        asyncio.run(Pool(start=2, sleep=_nap).run(busy))


def test_枠が戻る時刻は_今日なら時刻だけ_別の日なら日付と曜日も書く() -> None:
    # Issue #277：週の枠は何日も先に戻る
    import time

    from tansaku.application.usecases.pool import when_text

    now = time.mktime((2026, 12, 15, 10, 0, 0, 0, 0, -1))
    same = int(time.mktime((2026, 12, 15, 15, 0, 0, 0, 0, -1)))
    later = int(time.mktime((2026, 12, 18, 9, 30, 0, 0, 0, -1)))
    assert when_text(same, now) == "15:00 "
    assert when_text(later, now) == "12/18（金）09:30 "


def test_枠切れ後は待ち行列から送らない() -> None:
    calls = 0

    async def busy() -> None:
        nonlocal calls
        calls += 1
        await asyncio.sleep(0)
        raise LlmBusy("枠", resets_at=1000)

    async def run() -> None:
        pool = Pool(start=2, now=lambda: 0)
        results = await asyncio.gather(*(pool.run(busy) for _ in range(8)), return_exceptions=True)
        assert all(isinstance(r, LlmExhausted) for r in results)
        assert pool.status()["limit"] == pool.status()["waiting"] == 0
        assert pool.status()["reason"] == "ai"

    asyncio.run(run())
    assert calls == 2


def test_標準の上限は32件() -> None:
    w = Work()
    assert _run(Pool(), w, 40) == [1] * 40
    assert w.most == 32


def test_近い回復時刻まで未開始の仕事も待つ() -> None:
    now = 100
    sent: list[float] = []

    async def sleep(seconds: float) -> None:
        nonlocal now
        await asyncio.sleep(0)
        now += int(seconds)

    async def ask() -> int:
        sent.append(now)
        if len(sent) == 1:
            raise LlmBusy("枠", resets_at=180)
        return 1

    async def run() -> None:
        pool = Pool(start=1, now=lambda: now, sleep=sleep)
        assert list(await asyncio.gather(pool.run(ask), pool.run(ask))) == [1, 1]

    asyncio.run(run())
    assert len(sent) == 3 and min(sent[1:]) >= 180


def test_混雑で待つ間と上限を戻す間を区別する() -> None:
    attempts = 0

    async def sleep(_: float) -> None:
        assert pool.status()["reason"] == "ai"
        assert pool.status()["waiting"] == 1
        assert pool.status()["running"] == 0
        assert pool.status()["limit"] == 2

    async def work() -> None:
        nonlocal attempts
        attempts += 1
        async with pool.sending():
            assert pool.status()["running"] == 1
            if attempts == 1:
                raise LlmBusy("混雑")

    async def go() -> None:
        await pool.run(work)
        await pool.run(work)
        assert pool.status()["reason"] == "recovering"
        assert pool.status()["limit"] == 3
        for _ in range(3):
            await pool.run(work)
        assert pool.status()["reason"] == "no_waiting"
        assert pool.status()["limit"] == 4

    pool = Pool(start=4, sleep=sleep)
    asyncio.run(go())


def test_空き待ちの取消と送信失敗を数に残さない() -> None:
    async def go() -> None:
        pool = Pool(start=1)
        started = asyncio.Event()
        release = asyncio.Event()

        async def work() -> None:
            async with pool.sending():
                started.set()
                await release.wait()
                raise LlmFailed("失敗")

        first = asyncio.create_task(pool.run(work))
        await started.wait()
        other = asyncio.create_task(pool.run(work))
        await asyncio.sleep(0)
        snapshot = pool.status()
        other.cancel()
        release.set()
        await asyncio.gather(first, other, return_exceptions=True)
        assert snapshot["waiting"] == snapshot["running"] == 1
        assert snapshot["reason"] == "capacity"
        assert pool.status()["waiting"] == pool.status()["running"] == 0

    asyncio.run(go())
