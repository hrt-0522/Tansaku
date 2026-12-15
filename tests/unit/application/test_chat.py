"""画面のチャット（ADR 0035）。答えは地図への問い合わせ（道具）だけから作る。偽物の LLM で確かめる。"""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from tansaku.adapters.secrets.memory import MemoryCredentialStore
from tansaku.application.ports import ToolSpec
from tansaku.application.usecases import chat, source_tool
from tansaku.application.usecases import credentials as cred
from tansaku.domain.map import CodeMap
from tansaku.entrypoints.composition import index

SAMPLE = Path(__file__).parents[2] / "fixtures" / "sample_repo"
M = "sample_app"
KEY = "sk-ant-" + "api03-" + "k" * 40 + "ABCD"


@pytest.fixture(scope="module")
def code_map() -> CodeMap:
    return index(SAMPLE)


class FakeModel:
    """決めた道具を呼び、決めた文を返す偽物。渡されたものを覚える。"""

    def __init__(self, calls: list[tuple[str, dict[str, Any]]], text: str) -> None:
        self.calls = calls
        self.text = text
        self.seen: dict[str, Any] = {}

    async def ask(
        self, *, system: str, prompt: str, tools: list[ToolSpec], env: dict[str, str]
    ) -> str:
        self.seen = {"system": system, "prompt": prompt, "tools": tools, "env": env}
        by_name = {t.name: t for t in tools}
        for name, args in self.calls:
            by_name[name].run(args)
        return self.text


def _ask(code_map: CodeMap, model: FakeModel, **kw: Any) -> dict[str, Any]:
    store = MemoryCredentialStore()
    cred.save(store, "api_key", KEY)
    return asyncio.run(chat.ask(code_map, model, store, kw.pop("question", "何をする？"), **kw))


def test_道具は地図への問い合わせだけ(code_map: CodeMap) -> None:
    tools = chat.map_tools(code_map, [])
    assert {t.name for t in tools} == {
        "find_nodes",
        "node",
        "callers",
        "entries",
        "flow",
        "io",
        "features",
        "layers",
    }


def test_点を探す道具は_場所だけを返し_コードの本文は返さない(code_map: CodeMap) -> None:
    tools = {t.name: t for t in chat.map_tools(code_map, [])}
    got = tools["find_nodes"].run({"query": "place"})
    assert got["total"] >= 1
    hit = got["items"][0]
    assert set(hit) == {"id", "kind", "file", "line"}
    assert hit["id"] == f"{M}.services.orders.OrderService.place"


def test_呼ぶ元の道具(code_map: CodeMap) -> None:
    tools = {t.name: t for t in chat.map_tools(code_map, [])}
    got = tools["callers"].run({"id": f"{M}.util.log"})
    assert f"{M}.services.items.find" in {c["src"] for c in got["items"]}


def test_無い点は_道具がエラーを返す(code_map: CodeMap) -> None:
    tools = {t.name: t for t in chat.map_tools(code_map, [])}
    assert "error" in tools["node"].run({"id": "nope"})
    assert "error" in tools["flow"].run({"entry": "nope"})


def test_答えに_使った問い合わせと_出てきた点と_AI_の印を付ける(code_map: CodeMap) -> None:
    model = FakeModel(
        [("flow", {"entry": f"{M}.main.create_order", "zoom": 2})],
        "注文を受けて OrderService.place を呼びます（sample_app/main.py:17）。",
    )
    got = _ask(code_map, model, context={"view": "flow", "entry": f"{M}.main.create_order"})
    assert got["origin"] == "llm"
    assert got["answer"].startswith("注文を受けて")
    assert [q["tool"] for q in got["queries"]] == ["flow"]
    assert f"{M}.services.orders.OrderService.place" in got["nodes"]
    assert got["cited"] == [{"file": "sample_app/main.py", "line": 17, "known": True}]


def test_地図に無い場所を挙げたら_印を付ける(code_map: CodeMap) -> None:
    got = _ask(code_map, FakeModel([], "nope/x.py:3 にあります"))
    assert got["cited"] == [{"file": "nope/x.py", "line": 3, "known": False}]


def test_今見ているものと前のやり取りを添え_認証は環境でだけ渡す(code_map: CodeMap) -> None:
    model = FakeModel([], "はい")
    _ask(
        code_map,
        model,
        question="この流れは？",
        context={"view": "flow", "entry": f"{M}.main.create_order", "zoom": 1},
        history=[{"role": "user", "text": "前の質問"}, {"role": "assistant", "text": "前の答え"}],
    )
    assert f"{M}.main.create_order" in model.seen["prompt"]
    assert "前の質問" in model.seen["prompt"]
    assert "この流れは？" in model.seen["prompt"]
    assert KEY not in model.seen["prompt"] + model.seen["system"]
    assert model.seen["env"]["ANTHROPIC_API_KEY"] == KEY
    assert "地図" in model.seen["system"]


def test_認証が無ければ_LLM_を呼ばない(code_map: CodeMap) -> None:
    model = FakeModel([], "x")
    with pytest.raises(cred.NoCredential):
        asyncio.run(chat.ask(code_map, model, MemoryCredentialStore(), "q"))
    assert model.seen == {}


def test_長すぎる質問は断る(code_map: CodeMap) -> None:
    with pytest.raises(ValueError):
        _ask(code_map, FakeModel([], "x"), question="あ" * (chat.MAX_QUESTION + 1))


def test_答え方は簡潔にする決まりを持つ() -> None:
    # 利用者の声（Issue #119）：チャットの答えが長い。結論を先に、短く。
    assert "最初の 1 文で結論" in chat.SYSTEM
    assert "5 行" in chat.SYSTEM
    assert "箇条書きは 3 つまで" in chat.SYSTEM


# --- 送信許可があるリポジトリでは、本文も読む（Issue #263） ---


def _read(rel: str) -> str:
    return (SAMPLE / rel).read_text(encoding="utf-8")


def test_許可が無ければ_本文を読む道具は渡さない(code_map: CodeMap) -> None:
    model = FakeModel([], "はい")
    got = _ask(code_map, model)
    assert "read_source" not in {t.name for t in model.seen["tools"]}
    assert "本文は見られない" in model.seen["system"]
    assert got["source_sent"] is False


def test_許可があれば_本文を読む道具を渡し_読んだことを返す(code_map: CodeMap) -> None:
    model = FakeModel(
        [("read_source", {"file": "sample_app/main.py", "start": 1, "end": 5})], "はい"
    )
    got = _ask(code_map, model, read=_read)
    assert "read_source" in {t.name for t in model.seen["tools"]}
    assert "read_source" in model.seen["system"]
    assert "本文は見られない" not in model.seen["system"]
    assert got["source_sent"] is True
    assert [q["tool"] for q in got["queries"]] == ["read_source"]


def test_本文を読む道具は_地図にあるファイルだけを_番号付きで返す(code_map: CodeMap) -> None:
    tools = {t.name: t for t in chat.chat_tools(code_map, [], _read)}
    got = tools["read_source"].run({"file": "sample_app/main.py", "start": 1, "end": 2})
    assert got["lines"][0].startswith("1|")
    assert len(got["lines"]) == 2
    assert "error" in tools["read_source"].run({"file": "../secret.txt"})


def test_本文を読む回数には上限がある(code_map: CodeMap) -> None:
    tools = {t.name: t for t in chat.chat_tools(code_map, [], _read)}
    for _ in range(source_tool.READ_BUDGET):
        assert "error" not in tools["read_source"].run({"file": "sample_app/main.py"})
    assert "error" in tools["read_source"].run({"file": "sample_app/main.py"})
