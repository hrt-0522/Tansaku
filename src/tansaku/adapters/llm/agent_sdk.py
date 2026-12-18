"""Claude Agent SDK のアダプター（ADR 0016・0034・0035）。

- 組み込みの道具（ファイル・コマンド・Web）は持たせない。渡すのは地図への問い合わせだけ
- 手元の設定（CLAUDE.md・settings）は読ませない。空の作業フォルダで動かす
- 認証は子のプロセスの環境にだけ入れる。サーバーの環境変数には入れない
"""

from __future__ import annotations

import json
import logging
import re
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKError,
    RateLimitEvent,
    ResultError,
    ResultMessage,
    SdkMcpTool,
    TextBlock,
    create_sdk_mcp_server,
    query,
    tool,
)

from tansaku.application.ports import GenerationError, LlmBusy, LlmFailed, ToolSpec

SERVER = "tansaku_map"
MODEL = "claude-opus-5-5"
MAX_TURNS = 12
# tools=[] で組み込みの道具は消えるが、念のため名前でも断る
BUILTIN = [
    "Bash",
    "Read",
    "Write",
    "Edit",
    "MultiEdit",
    "NotebookEdit",
    "Glob",
    "Grep",
    "LS",
    "WebFetch",
    "WebSearch",
    "Task",
    "TodoWrite",
]


# SDK は読み取り失敗時に例外文や CLI 出力を記録する。並行する他の処理のログは保つ。
_generating = ContextVar("generating", default=False)


def _outside_generation(record: logging.LogRecord) -> bool:
    return not _generating.get()


@contextmanager
def _private_generation(options: ClaudeAgentOptions) -> Iterator[None]:
    # コールバックがないと子の標準エラーは親へ直接流れる。
    options.stderr = lambda _: None
    # 中間の logger が存在しない場合、親の getChildren() では子孫を拾えない。
    for name in (
        "claude_agent_sdk",
        "claude_agent_sdk._internal",
        "claude_agent_sdk._internal.transport",
    ):
        logger = logging.getLogger(name)
        logger.addFilter(_outside_generation)
        for child in logger.getChildren():
            child.addFilter(_outside_generation)
    token = _generating.set(True)
    try:
        yield
    finally:
        _generating.reset(token)


def sdk_tools(specs: list[ToolSpec]) -> list[SdkMcpTool[Any]]:
    out: list[SdkMcpTool[Any]] = []
    for spec in specs:

        async def handler(args: dict[str, Any], spec: ToolSpec = spec) -> dict[str, Any]:
            result = spec.run(args)
            return {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]}

        out.append(tool(spec.name, spec.description, spec.input_schema)(handler))
    return out


def build_options(
    system: str,
    specs: list[ToolSpec],
    env: dict[str, str],
    *,
    cwd: str | Path,
    schema: dict[str, Any] | None = None,
    max_turns: int = MAX_TURNS,
) -> ClaudeAgentOptions:
    server = create_sdk_mcp_server(name=SERVER, tools=sdk_tools(specs))
    return ClaudeAgentOptions(
        system_prompt=system,
        tools=[],
        mcp_servers={SERVER: server},
        allowed_tools=[f"mcp__{SERVER}__{s.name}" for s in specs],
        disallowed_tools=list(BUILTIN),
        permission_mode="dontAsk",
        setting_sources=[],
        max_turns=max_turns,
        model=MODEL,
        cwd=cwd,
        env=dict(env),
        output_format={"type": "json_schema", "schema": schema} if schema is not None else None,
    )


def busy_from(msg: Any) -> LlmBusy | None:
    """利用の上限に当たった知らせなら LlmBusy（Issue #268）。そうでなければ None。"""
    if isinstance(msg, RateLimitEvent) and msg.rate_limit_info.status == "rejected":
        return LlmBusy("Claude の利用の上限に当たりました", resets_at=msg.rate_limit_info.resets_at)
    if isinstance(msg, AssistantMessage) and msg.error == "rate_limit":
        return LlmBusy("Claude の利用の上限に当たりました")
    return None


_BUSY_STATUS = frozenset({429, 500, 502, 503, 529})
_RESETS = re.compile(r"\|(\d{10})\b")


def failure_from(msg: ResultMessage | ResultError) -> LlmFailed:
    """失敗の答え（is_error）を、上限・込み合い（LlmBusy）とほかに分ける（Issue #279）。

    答えの文は出さない（中身が入ることがある）。HTTP の番号と、枠が戻る時刻だけを使う。
    """
    status = msg.api_error_status
    if status in _BUSY_STATUS:
        m = _RESETS.search(msg.result or "") if isinstance(msg, ResultMessage) else None
        return LlmBusy(
            f"Claude が込み合っているか、利用の上限に当たりました（{status}）",
            resets_at=int(m.group(1)) if m else None,
            code=GenerationError.RATE_LIMIT if status == 429 else GenerationError.UNKNOWN,
        )
    if status is not None and 100 <= status <= 599:
        code = {401: GenerationError.AUTHENTICATION, 413: GenerationError.INPUT_TOO_LARGE}.get(
            status, GenerationError.UNKNOWN
        )
        return LlmFailed(f"LLM が答えを返せませんでした（API {status}）", code=code)
    return LlmFailed("LLM が答えを返せませんでした")


class AgentSdkChatModel:
    async def ask(
        self, *, system: str, prompt: str, tools: list[ToolSpec], env: dict[str, str]
    ) -> str:
        texts: list[str] = []
        with tempfile.TemporaryDirectory(prefix="tansaku-chat-") as cwd:
            options = build_options(system, tools, env, cwd=cwd)
            try:
                async for msg in query(prompt=prompt, options=options):
                    if isinstance(msg, AssistantMessage) and msg.parent_tool_use_id is None:
                        texts += [b.text for b in msg.content if isinstance(b, TextBlock)]
                    elif isinstance(msg, ResultMessage) and msg.is_error:
                        raise failure_from(msg)
            except LlmFailed:
                raise
            except ClaudeSDKError as e:  # 例外の文は出さず、種類だけ出す
                raise LlmFailed(f"LLM を呼べませんでした（{type(e).__name__}）") from None
        return "\n\n".join(t for t in texts if t.strip())


class AgentSdkArchitectModel:
    """裏で動く設計読み役（ADR 0044）。答えは決めた形（JSON Schema）で受け取る。"""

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
        out: Any = None
        with tempfile.TemporaryDirectory(prefix="tansaku-agent-") as cwd:
            options = build_options(system, tools, env, cwd=cwd, schema=schema, max_turns=max_turns)
            busy: LlmBusy | None = None
            auth: LlmFailed | None = None
            try:
                with _private_generation(options):
                    async for msg in query(prompt=prompt, options=options):
                        busy = busy_from(msg) or busy
                        if isinstance(msg, AssistantMessage):
                            auth = (
                                LlmFailed(
                                    "Claude の認証に失敗しました",
                                    code=GenerationError.AUTHENTICATION,
                                )
                                if msg.error == "authentication_failed"
                                else None
                            )
                        if isinstance(msg, ResultMessage):
                            if msg.is_error and busy is not None:
                                raise busy
                            if msg.is_error:
                                if auth is not None and msg.api_error_status is None:
                                    raise auth
                                raise failure_from(msg)
                            out = msg.structured_output
                            if out is None and msg.result:
                                out = _json_or_none(msg.result)
            except LlmFailed:
                raise
            except Exception as exc:  # noqa: BLE001 SDK の自由文を境界で破棄する
                if busy is not None:
                    raise busy from None
                if isinstance(exc, ResultError) and exc.api_error_status is not None:
                    raise failure_from(exc) from None
                if auth is not None:
                    raise auth from None
                code = (
                    GenerationError.NETWORK
                    if isinstance(exc, ConnectionError)
                    else GenerationError.UNKNOWN
                )
                raise LlmFailed("Claude を呼べませんでした", code=code) from None
        if not isinstance(out, dict):
            if busy is not None:
                raise busy
            if auth is not None:
                raise auth
            raise LlmFailed("LLM の答えが決めた形になっていませんでした")
        return out


def _json_or_none(text: str) -> Any:
    t = text.strip()
    if t.startswith("```"):
        t = t.strip("`").removeprefix("json").strip()
    try:
        return json.loads(t)
    except ValueError:
        return None
