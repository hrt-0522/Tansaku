"""Agent SDK のアダプター（ADR 0034・0035）。本物の LLM は呼ばず、渡す設定だけを確かめる。"""

import asyncio
import json
from typing import Any

from tansaku.adapters.llm.agent_sdk import SERVER, build_options, sdk_tools
from tansaku.application.ports import ToolSpec

SPEC = ToolSpec(
    "node",
    "点を出す",
    {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]},
    lambda a: {"id": a["id"], "file": "a.py", "line": 3},
)
ENV = {"ANTHROPIC_API_KEY": "x" * 30, "CLAUDE_CODE_OAUTH_TOKEN": ""}


def test_組み込みの道具は使わせず_地図の道具だけを許す() -> None:
    o = build_options("決まり", [SPEC], ENV, cwd="/tmp/empty")
    assert o.tools == []
    assert o.allowed_tools == [f"mcp__{SERVER}__node"]
    assert o.permission_mode == "dontAsk"
    assert "Bash" in o.disallowed_tools
    assert "Read" in o.disallowed_tools
    assert "WebFetch" in o.disallowed_tools
    assert o.setting_sources == []
    assert isinstance(o.mcp_servers, dict)
    assert set(o.mcp_servers) == {SERVER}
    assert o.system_prompt == "決まり"
    assert str(o.cwd) == "/tmp/empty"


def test_認証は子のプロセスの環境にだけ入れる() -> None:
    o = build_options("決まり", [SPEC], ENV, cwd="/tmp/empty")
    assert o.env == ENV


def test_道具は_プログラムの答えを_JSON_の文で返す() -> None:
    (t,) = sdk_tools([SPEC])

    async def call() -> dict[str, Any]:
        return await t.handler({"id": "app.x"})

    got = asyncio.run(call())
    assert json.loads(got["content"][0]["text"]) == {"id": "app.x", "file": "a.py", "line": 3}


def test_エージェントは答えの形を決め_回数の上限を渡す() -> None:
    schema = {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]}
    o = build_options("決まり", [SPEC], ENV, cwd="/tmp/empty", schema=schema, max_turns=7)
    assert o.output_format == {"type": "json_schema", "schema": schema}
    assert o.max_turns == 7
    assert o.tools == []
    assert o.setting_sources == []


def test_利用の上限に当たったら_込み合いとして知らせる() -> None:
    # Issue #268：上限に当たった頼みは、数を絞って頼み直す。ほかの失敗と分ける
    from claude_agent_sdk import AssistantMessage, RateLimitEvent, RateLimitInfo

    from tansaku.adapters.llm.agent_sdk import busy_from
    from tansaku.application.ports import LlmBusy

    hit = busy_from(AssistantMessage(content=[], model="m", error="rate_limit"))
    assert isinstance(hit, LlmBusy) and hit.resets_at is None
    ev = RateLimitEvent(RateLimitInfo(status="rejected", resets_at=1_800_000_000), "u", "s")
    got = busy_from(ev)
    assert isinstance(got, LlmBusy) and got.resets_at == 1_800_000_000
    ok = RateLimitEvent(RateLimitInfo(status="allowed_warning"), "u", "s")
    assert busy_from(ok) is None
    assert busy_from(AssistantMessage(content=[], model="m")) is None


def _result(status: int | None, text: str | None = None) -> Any:
    from claude_agent_sdk import ResultMessage

    return ResultMessage(
        subtype="success",
        duration_ms=1,
        duration_api_ms=1,
        is_error=True,
        num_turns=1,
        session_id="s",
        result=text,
        api_error_status=status,
    )


def test_呼び出しが落ちた答えは_上限と込み合いなら_込み合いとして知らせる() -> None:
    # Issue #279：「LLM が答えを返せませんでした（success）」で止まっていた
    from tansaku.adapters.llm.agent_sdk import failure_from
    from tansaku.application.ports import LlmBusy

    for status in (429, 500, 502, 503, 529):
        assert isinstance(failure_from(_result(status)), LlmBusy)
    got = failure_from(_result(429, "Claude AI usage limit reached|1800000000"))
    assert isinstance(got, LlmBusy) and got.resets_at == 1_800_000_000


def test_ほかの失敗は_HTTP_の番号だけを知らせる() -> None:
    from tansaku.adapters.llm.agent_sdk import failure_from
    from tansaku.application.ports import LlmBusy

    got = failure_from(_result(400, "秘密の文"))
    assert not isinstance(got, LlmBusy)
    assert "400" in str(got) and "秘密" not in str(got)
