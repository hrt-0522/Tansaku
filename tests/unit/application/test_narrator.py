"""教科書の語り役（Narrator。Issue #145）：章ごとに各歩の説明を頼む。何を頼むかはプログラムが決める。"""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from tansaku.adapters.parsing.scope_python import TreeSitterScopeReader
from tansaku.adapters.store.memory import MemoryInsightStore
from tansaku.application.ports import ToolSpec
from tansaku.application.usecases import narrator as uc
from tansaku.application.usecases.course import course
from tansaku.domain.map import CodeMap
from tansaku.entrypoints.composition import index

SAMPLE = Path(__file__).parents[2] / "fixtures" / "sample_repo"
REPO = "/repo"


@pytest.fixture(scope="module")
def code_map() -> CodeMap:
    return index(SAMPLE)


def _read(rel: str) -> str:
    return (SAMPLE / rel).read_text()


class FakeNarrator:
    def __init__(self, broken_once: bool = False) -> None:
        self.runs: list[dict[str, Any]] = []
        self.broken_once = broken_once

    async def run(
        self,
        *,
        system: str,
        prompt: str,
        tools: list[ToolSpec],
        env: dict[str, str],
        schema: dict[str, Any],
        max_turns: int,
    ) -> dict[str, Any]:
        task = json.loads(prompt.split(uc.TASK_MARK, 1)[1])
        self.runs.append({"system": system, "task": task, "schema": schema, "prompt": prompt})
        bad = self.broken_once
        self.broken_once = False
        return {
            "summary": "入口から順に処理が進みます。",
            "steps": [
                {"step": n, "text": "`ghost` を呼びます。" if bad else f"{n} 歩目の働きです。"}
                for n in task["asked"]
            ],
        }


def _narrate(
    code_map: CodeMap, model: FakeNarrator, store: MemoryInsightStore, read: Any = _read
) -> dict[str, int]:
    return asyncio.run(
        uc.narrate(
            code_map,
            model,
            store,
            {},
            repo=REPO,
            read=read,
            scopes=TreeSitterScopeReader(),
        )
    )


def test_機能の章ごとに1回_この章で説明する歩みだけを頼む(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    model = FakeNarrator()
    got = _narrate(code_map, model, store)
    feats = [ch for ch in course(code_map).chapters if ch.kind == "feature"]
    assert len(model.runs) == len(feats) == got["chapters"]
    first = model.runs[1]["task"]  # POST /orders
    explain = [s.order for s in feats[1].steps if s.status == "explain"]
    assert first["asked"] == explain
    step1 = first["steps"][0]
    assert step1["source"].startswith("17|")  # 行の番号つきの本文
    assert step1["exits"] == ["return svc.place(payload)"]
    assert model.runs[0]["schema"]["required"] == ["summary", "steps"]


def test_ソースを送らないときは本文を入れない(code_map: CodeMap) -> None:
    model = FakeNarrator()
    _narrate(code_map, model, MemoryInsightStore(), read=None)
    assert all("source" not in s for r in model.runs for s in r["task"]["steps"])


def test_説明は章の歩みに_AI_の印つきで付く(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    _narrate(code_map, FakeNarrator(), store)
    c = course(code_map)
    ch = next(x for x in c.chapters if x.kind == "feature" and x.title == "POST /orders")
    view = {
        "id": ch.id,
        "entry": ch.entry,
        "steps": [{"order": s.order, "status": s.status} for s in ch.steps],
    }
    out = uc.attach(view, ch, store, repo=REPO, read=_read, scopes=TreeSitterScopeReader())
    assert out["narration"]["summary"] == "入口から順に処理が進みます。"
    assert out["narration"]["origin"] == "llm"
    first = out["steps"][0]
    assert first["text"] == {"text": "1 歩目の働きです。", "unverified": [], "origin": "llm"}
    shared = next(s for s in out["steps"] if s["status"] == "shared")
    assert "text" not in shared
    # 許可を「送らない」に変えると、本文を入れた説明は出さない
    store.set_consent(REPO, False)
    again = uc.attach(view, ch, store, repo=REPO, read=_read, scopes=TreeSitterScopeReader())
    assert "narration" not in again


def test_地図に無い名前を書いたら_誤りを添えて1回頼み直す(code_map: CodeMap) -> None:
    model = FakeNarrator(broken_once=True)
    _narrate(code_map, model, MemoryInsightStore())
    feats = [ch for ch in course(code_map).chapters if ch.kind == "feature"]
    assert len(model.runs) == len(feats) + 1
    assert "ghost" in model.runs[1]["prompt"]


def test_同じ中身なら使い回し_LLM_を呼ばない(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    _narrate(code_map, FakeNarrator(), store)
    again = FakeNarrator()
    got = _narrate(code_map, again, store)
    assert again.runs == [] and got["reused"] == got["chapters"]
