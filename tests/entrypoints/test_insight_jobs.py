"""解説を作る仕事：枠を使い切ったら、枠が戻る時刻に自動で続きを作る（Issue #277）。"""

import time
from typing import Any

from tansaku.application.usecases.pool import LlmExhausted
from tansaku.entrypoints.server.app import InsightJobs


def test_枠を使い切ったら_戻る時刻に自動で始め直し_最後は済になる() -> None:
    jobs = InsightJobs(resume_margin=0.0)
    calls: list[int] = []

    async def work(progress: Any, steps: Any) -> None:
        calls.append(1)
        if len(calls) == 1:
            raise LlmExhausted(int(time.time()))  # もう戻っている枠

    jobs.start("m", work)
    deadline = time.time() + 5
    while time.time() < deadline and jobs.state["m"]["status"] != "done":
        time.sleep(0.02)
    assert len(calls) == 2
    assert jobs.state["m"]["status"] == "done"


def test_止まっている間は_自動で続きを作る時刻を知らせる() -> None:
    jobs = InsightJobs(resume_margin=0.0)
    later = int(time.time()) + 3600

    async def work(progress: Any, steps: Any) -> None:
        raise LlmExhausted(later)

    jobs.start("m", work)
    jobs.wait(5)
    st = jobs.state["m"]
    assert st["status"] == "failed"
    assert st["resume_at"] == later
    assert "自動で続きを作ります" in st["error"]
    assert "Claude" not in st["error"]
    jobs.cancel_resume("m")


def test_戻る時刻が分からない込み合いで止まっても_あとで始め直す() -> None:
    from tansaku.application.ports import LlmBusy

    jobs = InsightJobs(resume_margin=0.0)

    async def work(progress: Any, steps: Any) -> None:
        raise LlmBusy("込み合い")

    jobs.start("m", work)
    jobs.wait(5)
    st = jobs.state["m"]
    assert st["status"] == "failed" and st["resume_at"] > time.time() + 60
    assert "m" in jobs.timers
    jobs.cancel_resume("m")


def test_取り消した予約が遅れて動いても前の生成対象を再開しない() -> None:
    jobs = InsightJobs()
    sent: list[int] = []

    async def work(progress: Any, steps: Any) -> None:
        sent.append(1)

    jobs._resume_later("m", work, int(time.time()) + 3600)
    timer = jobs.timers["m"]
    jobs.cancel_resume("m")
    timer.function()
    jobs.wait()
    assert not sent
