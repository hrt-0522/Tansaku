"""実 SDK の通知型と擬似時計で、無応答の境界を確かめる。"""

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any, cast

import pytest
from openai_codex import Thread
from openai_codex.client import CodexClient

from tansaku.adapters.llm import codex
from tansaku.application.ports import LlmFailed


@pytest.mark.parametrize(
    ("method", "fields", "active"),
    [
        ("item/agentMessage/delta", {"delta": "答"}, True),
        ("item/reasoning/textDelta", {"delta": "考", "contentIndex": 0}, True),
        ("item/reasoning/summaryTextDelta", {"delta": "要", "summaryIndex": 0}, True),
        ("item/plan/delta", {"delta": "計画"}, True),
        ("item/completed", {"item": {"type": "reasoning", "summary": ["考"], "id": "r"}}, True),
        ("item/completed", {"item": {"type": "agentMessage", "text": "文", "id": "a"}}, True),
        ("item/agentMessage/delta", {"delta": ""}, False),
        ("item/reasoning/textDelta", {"delta": " ", "contentIndex": 0}, False),
        ("item/completed", {"item": {"type": "reasoning", "summary": [""], "id": "r"}}, False),
        ("item/completed", {"item": {"type": "agentMessage", "text": "", "id": "a"}}, False),
        ("item/agentMessage/delta", {"unexpected": "未知"}, False),
        ("item/completed", {"item": {"type": "userMessage", "content": [], "id": "u"}}, False),
        ("item/commandExecution/outputDelta", {"delta": "別の出力"}, False),
    ],
)
def test_モデル応答だけが期限を延ばす(
    monkeypatch: pytest.MonkeyPatch, method: str, fields: dict[str, Any], active: bool
) -> None:
    now = 0
    monkeypatch.setattr(codex, "monotonic", lambda: now)
    client = CodexClient()
    notify = client._coerce_notification
    ids = {"threadId": "t", "turnId": "1", "itemId": "i", "completedAtMs": 1}

    def stream() -> Iterator[Any]:
        nonlocal now
        for now in (100, 200, 300):
            yield notify(method, {**ids, **fields})
        now = 409
        yield notify(
            "item/completed", {**ids, "item": {"type": "agentMessage", "id": "a", "text": "答"}}
        )
        yield notify(
            "turn/completed",
            {"threadId": "t", "turn": {"id": "1", "items": [], "status": "completed"}},
        )

    thread = cast(
        Thread, SimpleNamespace(turn=lambda *a, **kw: SimpleNamespace(id="1", stream=stream))
    )
    if active:
        assert codex._turn(thread, "質問", {}, client) == "答"
    else:
        with pytest.raises(LlmFailed, match="110"):
            codex._turn(thread, "質問", {}, client)


@pytest.mark.parametrize("first", [True, False])
def test_期限ちょうどの応答で待ちを再開しない(monkeypatch: pytest.MonkeyPatch, first: bool) -> None:
    now = 0
    monkeypatch.setattr(codex, "monotonic", lambda: now)
    with pytest.raises(LlmFailed, match="110"), codex._watch(CodexClient()) as renew:
        if not first:
            now = 109
            renew()
        now += 110
        renew()
