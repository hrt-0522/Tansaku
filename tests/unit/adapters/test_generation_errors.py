"""合成した SDK の失敗だけで解説の原因を確かめる（#317）。"""

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import pytest
from claude_agent_sdk import AssistantMessage, ResultError, ResultMessage
from openai_codex.generated.v2_all import CodexErrorInfo

from tansaku.adapters.llm import agent_sdk, codex
from tansaku.application.ports import LlmBusy, LlmFailed

SECRET = "sk-secret def source(): prompt CLI 401 modelNotFound"


@pytest.mark.parametrize(
    ("info", "code"),
    [
        ("unauthorized", "authentication"),
        ("modelNotFound", "model_unavailable"),
        ("contextWindowExceeded", "input_too_large"),
        ("usageLimitExceeded", "rate_limit"),
        ("projectSpendLimitExceeded", "rate_limit"),
        ({"responseStreamDisconnected": {"httpStatusCode": None}}, "network"),
        ({"httpConnectionFailed": {"httpStatusCode": 401}}, "authentication"),
        ({"httpConnectionFailed": {"httpStatusCode": 403}}, "unknown"),
        ("serverOverloaded", "unknown"),
        ("other", "unknown"),
    ],
)
def test_codexの構造化された原因(info: object, code: str) -> None:
    failure = codex._failure(CodexErrorInfo.model_validate(info))
    assert failure.code == code


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (401, "authentication"),
        (413, "input_too_large"),
        (429, "rate_limit"),
        (503, "unknown"),
        (404, "unknown"),
        (400, "unknown"),
        (None, "unknown"),
    ],
)
def test_claudeの自由文から推定しない(status: int | None, code: str) -> None:
    failure = agent_sdk.failure_from(
        ResultMessage(
            subtype=SECRET,
            duration_ms=1,
            duration_api_ms=1,
            is_error=True,
            num_turns=1,
            session_id="s",
            result=SECRET,
            api_error_status=status,
        )
    )
    assert SECRET not in str(failure)
    assert failure.code == code
    assert isinstance(failure, LlmBusy) == (status in (429, 503))


@pytest.mark.parametrize(
    ("exc", "code"),
    [
        (ConnectionResetError(SECRET), "network"),
        (RuntimeError(SECRET), "unknown"),
        (ResultError(SECRET, {"api_error_status": 401}), "authentication"),
        (None, "authentication"),
    ],
)
def test_claudeの通知と例外(
    monkeypatch: pytest.MonkeyPatch,
    exc: Exception | None,
    code: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def query(**kwargs: Any) -> AsyncIterator[Any]:
        if exc:
            raise exc
        yield AssistantMessage(content=[], model="m", error="authentication_failed")
        yield ResultMessage(
            subtype=SECRET,
            duration_ms=1,
            duration_api_ms=1,
            is_error=True,
            num_turns=1,
            session_id="s",
            result=SECRET,
        )

    monkeypatch.setattr(agent_sdk, "query", query)
    with pytest.raises(LlmFailed) as caught:
        asyncio.run(
            agent_sdk.AgentSdkArchitectModel().run(
                system=SECRET, prompt=SECRET, tools=[], env={}, schema={}, max_turns=1
            )
        )
    assert SECRET not in str(caught.value) + caplog.text
    assert caught.value.code == code


def test_claudeのCLI出力とSDKログを残さない(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import logging
    import sys

    logger = logging.getLogger("claude_agent_sdk._internal.query")

    async def query(**kwargs: Any) -> AsyncIterator[Any]:
        stderr = kwargs["options"].stderr
        if stderr is None:
            print(SECRET, file=sys.stderr)
        else:
            stderr(SECRET)
        logger.error(SECRET)
        yield ResultMessage(
            subtype=SECRET,
            duration_ms=1,
            duration_api_ms=1,
            is_error=True,
            num_turns=1,
            session_id="s",
        )

    monkeypatch.setattr(agent_sdk, "query", query)
    with pytest.raises(LlmFailed):
        asyncio.run(
            agent_sdk.AgentSdkArchitectModel().run(
                system=SECRET, prompt=SECRET, tools=[], env={}, schema={}, max_turns=1
            )
        )
    logger.warning("outside")
    assert "outside" in caplog.text
    assert SECRET not in capsys.readouterr().err + caplog.text
