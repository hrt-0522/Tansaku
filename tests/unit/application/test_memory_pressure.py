import asyncio
import threading

from tansaku.application.ports import LlmBusy
from tansaku.application.usecases.pool import Pool


def test_安定ごとに増え警告は一度だけ半減し危険後は安定を待つ() -> None:
    from tansaku.application.usecases.pool import MemoryLimit

    m = MemoryLimit()
    assert [m.sample(1, t) for t in (0, 9, 10, 20, 30, 40)] == [4, 4, 5, 6, 7, 8]
    assert [m.sample(2, t) for t in range(41, 52)] == [4] * 11
    assert m.sample(4, 52) == m.sample(2, 53) == 0
    assert [m.sample(1, t) for t in (54, 63, 64)] == [0, 0, 1]
    assert m.sample(1, 74) == 2
    for t in range(84, 500, 10):
        m.sample(1, t)
    assert m.sample(1, 500) == 32
    assert m.sample(4, 501) == 0
    assert m.sample(None, 502) == 1
    assert m.sample(None, 600) == 1


def test_監視は危険時に再試行と新規を止め実行中ゼロから再開する() -> None:
    async def go() -> None:
        updated = asyncio.Event()
        poll = asyncio.Event()
        level, now = 1, 0.0
        loop_thread = threading.get_ident()
        sent: list[float] = []

        async def tick(_: float) -> None:
            updated.set()
            await poll.wait()
            poll.clear()

        def read() -> int:
            assert threading.get_ident() != loop_thread
            return level

        async def advance(value: int, t: float) -> None:
            nonlocal level, now
            await updated.wait()
            updated.clear()
            level, now = value, t
            poll.set()
            await updated.wait()

        busy = asyncio.Event()
        finish = asyncio.Event()

        async def ask() -> int:
            sent.append(now)
            if len(sent) == 1:
                await busy.wait()
                raise LlmBusy("混雑")
            await finish.wait()
            return 7

        pool = Pool(sleep=lambda _: asyncio.sleep(0))
        before = asyncio.all_tasks()
        async with pool.monitor(read, clock=lambda: now, sleep=tick):
            first = asyncio.create_task(pool.run(ask))
            running = asyncio.create_task(pool.run(ask))
            await asyncio.sleep(0)
            await advance(4, 1)
            busy.set()
            finish.set()
            assert await running == 7
            new = asyncio.create_task(pool.run(ask))
            cancelled = asyncio.create_task(pool.run(ask))
            await advance(1, 2)
            cancelled.cancel()
            await asyncio.gather(cancelled, return_exceptions=True)
            await advance(1, 11)
            assert pool.status()["reason"] == "recovering"
            assert pool.status()["limit"] == 0
            assert pool.status()["waiting"] == 2
            assert sent == [0, 0] and pool.limit == 16
            await advance(1, 12)
            assert list(await asyncio.gather(first, new)) == [7, 7]
            assert sent == [0, 0, 12, 12]
        assert asyncio.all_tasks() == before

    asyncio.run(asyncio.wait_for(go(), 3))


def test_メモリとAIの小さい方で待ち取得失敗でも進む() -> None:
    async def go() -> None:
        for value, start, expected in [(1, 32, 4), (2, 32, 2), (1, 2, 2), (None, 32, 1)]:
            pool = Pool(start=start)
            active = peak = 0

            async def job() -> None:
                nonlocal active, peak
                active += 1
                peak = max(peak, active)
                await asyncio.sleep(0)
                active -= 1

            def read(level: int | None = value) -> int | None:
                return level

            async with pool.monitor(read):
                await asyncio.gather(*(pool.run(job) for _ in range(40)))
            assert peak == expected

    asyncio.run(go())


def test_監視の例外でも危険から戻り利用枠の待機を守る() -> None:
    reads = 0

    def read() -> int:
        nonlocal reads
        reads += 1
        if reads == 1:
            return 4
        raise RuntimeError("取得失敗")

    async def go() -> None:
        now = 100.0
        sent = []

        async def wait(delay: float) -> None:
            nonlocal now
            now += delay

        pool = Pool(start=2, now=lambda: now, sleep=wait)

        async def ask() -> None:
            async with pool.sending():
                sent.append(now)
                if len(sent) == 1:
                    raise LlmBusy("枠", resets_at=180)

        async with pool.monitor(read, sleep=lambda _: asyncio.sleep(0)):
            await asyncio.gather(pool.run(ask), pool.run(ask))
        assert sent == [100, 180, 180]

    asyncio.run(asyncio.wait_for(go(), 1))


def test_検証後の送信も危険時に待ちジョブ中止で監視を残さない() -> None:
    async def go() -> None:
        level = 1
        paused = asyncio.Event()
        retry = asyncio.Event()
        sent = []
        pool = Pool()

        async def tick(_: float) -> None:
            if pool._memory == 0:
                paused.set()
            await asyncio.sleep(0)

        async def work() -> None:
            nonlocal level
            async with pool.sending():
                sent.append(1)
                level = 4
                await paused.wait()
            retry.set()
            async with pool.sending():
                sent.append(2)

        async def build() -> None:
            async with pool.monitor(lambda: level, sleep=tick):
                await pool.run(work)

        before = asyncio.all_tasks()
        task = asyncio.create_task(build())
        await retry.wait()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        assert task.cancelled() and sent == [1]
        assert asyncio.all_tasks() == before
        async with pool.monitor(lambda: 1):
            assert await pool.run(lambda: asyncio.sleep(0, result=42)) == 42

    asyncio.run(asyncio.wait_for(go(), 3))


def test_メモリ状態と実効上限を区別する() -> None:
    async def go() -> None:
        for level, state, limit, reason in [
            (1, "normal", 4, "ramping_up"),
            (2, "warning", 2, "memory"),
            (4, "critical", 0, "memory"),
            (None, "unknown", 1, "memory"),
            (9, "unknown", 1, "memory"),
        ]:
            pool = Pool()

            def read(value: int | None = level) -> int | None:
                return value

            async with pool.monitor(read):
                snapshot = pool.status()
                assert snapshot["memory_pressure"] == state
                assert snapshot["limit"] == snapshot["memory_limit"] == limit
                assert snapshot["reason"] == reason
                assert snapshot["ai_limit"] == 32
            assert pool.status()["memory_limit"] is None

    asyncio.run(go())
