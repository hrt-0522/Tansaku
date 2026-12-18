"""実 SDK に偽 app-server を渡す。鍵・実モデル・ネットワーク不要。"""

import asyncio
import json
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from openai_codex.api import TurnHandle
from openai_codex.models import Notification

from tansaku.adapters.llm import codex
from tansaku.application.ports import LlmBusy, LlmFailed, ToolSpec
from tansaku.application.usecases.pool import Pool

SERVER = r"""
import json, os, sys, pathlib, time
home = pathlib.Path(os.environ["CODEX_HOME"])
assert not os.listdir(".") and "OPENAI_API_KEY" not in os.environ
assert sys.argv[1] == "app-server" and "--strict-config" in sys.argv
assert all("features."+x+"=false" in sys.argv for x in
           ["shell_tool","view_image","unified_exec","apps","plugins","hooks","multi_agent"])
assert 'web_search="disabled"' in sys.argv and 'mcp_servers={}' in sys.argv
catalog=json.loads((pathlib.Path(os.environ["HOME"])/"models.json").read_text())["models"][0]
assert catalog["shell_type"]=="disabled" and catalog["apply_patch_tool_type"] is None
def send(**msg):
    print(json.dumps(msg),flush=True)
n=0
for line in sys.stdin:
    req=json.loads(line)
    method=req["method"]
    if "id" not in req: continue
    p=req["params"]
    if method=="initialize":
        if (home/"hang").exists(): time.sleep(10)
        result=dict(userAgent="codex_python_sdk/0.178.0")
    elif method=="account/read":
        account=dict(type="chatgpt",email=None,planType="plus")
        if (home/"api").exists(): account=dict(type="apiKey")
        if (home/"logout").exists() and not (home/"done").exists(): account=None
        result=dict(account=account,requiresOpenaiAuth=True)
    elif method=="account/login/start":
        assert p=={"type":"chatgpt"}
        send(id=req["id"],result=dict(type="chatgpt",loginId="l",authUrl="https://auth.openai.com/authorize"))
        time.sleep(0.1)
        (home/"done").touch()
        send(method="account/login/completed",params=dict(loginId="l",success=True))
        continue
    elif method=="thread/start":
        assert p["ephemeral"] and p["sandbox"]=="read-only" and p["approvalPolicy"]=="never"
        assert p["cwd"]==os.getcwd() and p["modelProvider"]=="openai"
        (home/"models").write_text(json.dumps([catalog["slug"],p["model"]]))
        (home/"instructions").write_text(p["baseInstructions"])
        thread=dict(id="t",sessionId="s",cliVersion="0.178.0",createdAt=0,updatedAt=0,
                    cwd=os.getcwd(),ephemeral=True,modelProvider="openai",preview="",
                    source="vscode",status=dict(type="idle"),turns=[])
        result=dict(thread=thread,approvalPolicy="never",approvalsReviewer="user",cwd=os.getcwd(),
          model="unexpected" if (home/"mismatch").exists() else p["model"],modelProvider="openai",sandbox=dict(type="readOnly",networkAccess=False))
    elif method=="turn/start":
        assert p["outputSchema"]["additionalProperties"] is False
        (home/"turn-model").write_text(str(p.get("model")))
        n+=1
        (home/str(n)).write_text(p["input"][0]["text"])
        if (home/"barrier").exists():
            (home/f"active-{os.getpid()}").touch()
            deadline=time.monotonic()+5
            while not (home/"release").exists():
                if time.monotonic()>deadline: raise TimeoutError
                time.sleep(0.01)
        if (home/"rpc").exists():
            send(id=req["id"],error=json.loads((home/"rpc").read_text()))
            continue
        turn=dict(id=str(n),items=[],status="inProgress")
        send(id=req["id"],result=dict(turn=turn))
        if (home/"limits").exists():
            send(method="account/rateLimits/updated",
                 params=dict(rateLimits=json.loads((home/"limits").read_text())))
        if (home/"failure").exists():
            mode,info=json.loads((home/"failure").read_text())
            error=dict(message="秘密 429 retry limit",codexErrorInfo=info)
            if mode=="completed":
                turn.update(status="failed",error=error)
                send(method="turn/completed",params=dict(threadId="t",turn=turn))
                continue
            send(method="error",params=dict(threadId="t",turnId=str(n),error=error,
                 willRetry=mode=="retry"))
            if mode=="error":
                turn.update(status="failed")
                send(method="turn/completed",params=dict(threadId="t",turn=turn))
                continue
        if (home/"continuous").exists():
            for method in ("item/agentMessage/delta","item/reasoning/textDelta","item/reasoning/summaryTextDelta"):
                send(method=method,params=dict(threadId="t",turnId=str(n),itemId="a",delta="文",contentIndex=0,summaryIndex=0))
        if (home/"delta").exists():
            send(method="item/agentMessage/delta",params=dict(threadId="t",turnId=str(n),itemId="a",delta="秘密"))
        if (home/("block"+str(n))).exists():
            print("秘密",file=sys.stderr,flush=True)
            time.sleep(2)
            (home/"wait-finished").touch()
        if (home/"reroute").exists():
            send(method="model/rerouted",params=dict(threadId="t",turnId=str(n),
                 fromModel=p["model"],toModel="unexpected",reason="highRiskCyberActivity"))
        msg=(home/"answers").read_text().splitlines()[n-1]
        send(method="item/completed",params=dict(threadId="t",turnId=str(n),completedAtMs=1,
             item=dict(id="a",type="agentMessage",text=msg)))
        turn["status"]="completed"
        send(method="turn/completed",params=dict(threadId="t",turn=turn))
        continue
    else: raise AssertionError(method)
    send(id=req["id"],result=result)
"""


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    binary = tmp_path / "fake codex"
    binary.write_text(f"#!{sys.executable}\n" + SERVER)
    binary.chmod(0o700)
    monkeypatch.setattr(codex, "bundled_codex_path", lambda: binary)
    monkeypatch.setattr(codex, "SYSTEM_CONFIG", tmp_path / "absent")
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-inherit")
    directory = tmp_path / "codex"
    directory.mkdir()
    return directory


def answers(home: Path, *data: dict[str, Any]) -> None:
    (home / "answers").write_text("\n".join(json.dumps({"result": x}) for x in data))


def test_認証種別と設定を確認し未対応なら止まる(home: Path) -> None:
    assert codex.status(home)["configured"]
    (home / "api").touch()
    assert not codex.status(home)["configured"]
    (home / "logout").touch()
    assert codex.status(home)["can_login"]
    (home / "config.toml").touch()
    assert codex.status(home)["setup"] == codex.UNSUPPORTED


def test_許した地図照会だけを実行し構造化結果を返す(home: Path) -> None:
    answers(home, {"tool": "entries", "arguments": "{}"}, {"answer": "答え"})
    spec = ToolSpec("entries", "入口", {"type": "object"}, lambda a: {"total": 7})
    model = codex.CodexModel(home)
    assert asyncio.run(model.ask(system="地図", prompt="質問", tools=[spec], env={})) == "答え"
    assert json.loads((home / "2").read_text())["data"] == {"total": 7}


@pytest.mark.parametrize(
    "bad",
    [
        {"tool": "read_source", "arguments": "{}"},
        {"answer": 42},
        {"tool": "shell", "arguments": "{}"},
    ],
)
def test_未知の道具と不正な出力は拒否(home: Path, bad: dict[str, Any]) -> None:
    answers(home, bad)
    with pytest.raises(LlmFailed, match="Codex"):
        asyncio.run(codex.CodexModel(home).ask(system="", prompt="質問", tools=[], env={}))
    assert not (home / "2").exists()


def test_認証待ちも打ち切る(home: Path) -> None:
    (home / "hang").touch()
    with pytest.raises(Exception, match="closed|running"), codex._session(home, 0.2):
        pytest.fail("応答なし")


def test_ログインはSDKからブラウザへ渡し画面にURLを返さない(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    from tansaku.entrypoints.server.app import create_app

    (home / "logout").touch()
    visited: list[str] = []

    def visit(url: str) -> bool:
        visited.append(url)
        return True

    monkeypatch.setattr("webbrowser.open", visit)
    c = TestClient(create_app(cache_dir=home.parent))
    c.put("/api/settings/provider", json={"provider": "codex"})
    response = c.post("/api/settings/codex/login")
    assert response.status_code == 200
    assert response.json()["configured"]
    assert visited == ["https://auth.openai.com/authorize"]
    assert "authorize" not in response.text


def test_解説の構造を守り照会上限で終了する(home: Path) -> None:
    from tansaku.application.usecases.architect_prompt import MODULES_SCHEMA

    model = codex.CodexModel(home)
    answers(home, {"modules": []})
    spec = ToolSpec("entries", "入口", {"type": "object"}, lambda a: {"total": 7})

    def run() -> dict[str, Any]:
        return asyncio.run(
            model.run(
                system="解説",
                prompt="質問",
                tools=[spec],
                env={},
                schema=MODULES_SCHEMA,
                max_turns=1,
            )
        )

    assert run() == {"modules": []}
    answers(home, {"modules": [{"module": "不完全"}]})
    with pytest.raises(LlmFailed):
        run()
    answers(home, {"tool": "entries", "arguments": "{}"}, {"modules": []})
    with pytest.raises(LlmFailed):
        run()
    assert not (home / "2").exists()


def test_固定カタログとSDKの送信モデルを確認する(home: Path) -> None:
    answers(home, {"answer": "日本語"})
    model = codex.CodexModel(home)
    asyncio.run(model.ask(system="", prompt="質問", tools=[], env={}))
    assert json.loads((home / "models").read_text()) == ["gpt-6.2-sol", "gpt-6.2-sol"]
    assert (home / "turn-model").read_text() == "gpt-6.2-sol"
    assert codex.status(home)["model"] == "gpt-6.2-sol"


def test_別モデルが選ばれたら質問を送らない(home: Path) -> None:
    (home / "mismatch").touch()
    answers(home, {"answer": "別のモデル"})
    with pytest.raises(LlmFailed):
        asyncio.run(codex.CodexModel(home).ask(system="", prompt="質問", tools=[], env={}))
    assert not (home / "1").exists()


def test_ターン中のモデル変更通知も受け付けない(home: Path) -> None:
    (home / "reroute").touch()
    answers(home, {"answer": "別モデルからの返事"})
    with pytest.raises(LlmFailed):
        asyncio.run(codex.CodexModel(home).ask(system="", prompt="質問", tools=[], env={}))


@pytest.mark.parametrize(("delta", "turn"), [(False, 1), (True, 1), (False, 2)])
def test_通知待ちで止まったSDKを解放する(
    home: Path, monkeypatch: pytest.MonkeyPatch, delta: bool, turn: int
) -> None:
    monkeypatch.setattr(codex, "IDLE_SECONDS", 0.2)
    (home / f"block{turn}").touch()
    if delta:
        (home / "delta").touch()
    answers(home, {"tool": "entries", "arguments": "{}"}, {"answer": "答え"})
    spec = ToolSpec("entries", "入口", {"type": "object"}, lambda a: {"total": 7})
    model = codex.CodexModel(home)
    with pytest.raises(LlmFailed, match="110") as caught:
        if delta:
            asyncio.run(
                model.run(system="", prompt="解説", tools=[], env={}, schema={}, max_turns=1)
            )
        else:
            asyncio.run(model.ask(system="", prompt="質問", tools=[spec], env={}))
    assert "秘密" not in str(caught.value)
    assert caught.value.code == "idle_timeout"
    assert (home / str(turn)).exists()
    assert not (home / "wait-finished").exists()


@pytest.mark.parametrize("failure", [False, True])
def test_SDKが届ける断片で生成を続け終了時に監視を残さない(
    home: Path, monkeypatch: pytest.MonkeyPatch, failure: bool
) -> None:
    (home / "continuous").touch()
    answers(home, {"answer": "答え"})
    if failure:
        (home / "reroute").touch()
    now = 0
    stream = TurnHandle.stream
    watchers: set[threading.Thread] = set()
    before = set(threading.enumerate())

    def timed(handle: TurnHandle) -> Iterator[Notification]:
        nonlocal now
        for event in stream(handle):
            new = set(threading.enumerate()) - before
            assert not any(isinstance(t, threading.Timer) for t in new)
            watchers.update(t for t in new if t.name == "codex-idle")
            now += 100
            yield event

    monkeypatch.setattr(codex, "monotonic", lambda: now)
    monkeypatch.setattr(TurnHandle, "stream", timed)
    ask = codex.CodexModel(home).ask(system="", prompt="質問", tools=[], env={})
    if failure:
        with pytest.raises(LlmFailed, match="モデル"):
            asyncio.run(ask)
    else:
        assert asyncio.run(ask) == "答え"
        assert now == 500
    assert len(watchers) == 1
    assert not any(t.is_alive() for t in watchers)


async def explain(model: codex.CodexModel) -> dict[str, Any]:
    return await model.run(system="", prompt="章", tools=[], env={}, schema={}, max_turns=1)


def test_同じCodexで4件のターンが同時に応答を待てる(home: Path) -> None:
    answers(home, {"ok": True})
    (home / "barrier").touch()
    model = codex.CodexModel(home)

    async def run() -> None:
        pool = Pool()
        batch = asyncio.gather(*(pool.run(lambda: explain(model)) for _ in range(4)))
        deadline = time.monotonic() + 4
        while len(list(home.glob("active-*"))) < 4 and time.monotonic() < deadline:
            await asyncio.sleep(0.01)
        active = len(list(home.glob("active-*")))
        (home / "release").touch()
        assert await batch == [{"ok": True}] * 4
        assert active == 4

    asyncio.run(run())


@pytest.mark.parametrize("mode", ["completed", "error"])
@pytest.mark.parametrize(
    "info",
    [
        "serverOverloaded",
        "rateLimitExceeded",
        "usageLimitExceeded",
        {"responseTooManyFailedAttempts": {"httpStatusCode": 429}},
    ],
)
def test_確定した混雑だけ解説で知らせる(home: Path, mode: str, info: object) -> None:
    (home / "failure").write_text(json.dumps([mode, info]))
    model = codex.CodexModel(home)
    with pytest.raises(LlmBusy, match="Codex") as caught:
        asyncio.run(explain(model))
    assert caught.value.resets_at is None
    assert "秘密" not in str(caught.value)
    with pytest.raises(LlmFailed) as chat:
        asyncio.run(model.ask(system="", prompt="質問", tools=[], env={}))
    assert str(chat.value) == codex.FAIL


@pytest.mark.parametrize(
    "info",
    [
        "unauthorized",
        "modelNotFound",
        "sandboxError",
        "other",
        "projectSpendLimitExceeded",
        {"httpConnectionFailed": {"httpStatusCode": 403}},
        None,
    ],
)
def test_通常の失敗は文にかかわらず頼み直さない(home: Path, info: object) -> None:
    (home / "failure").write_text(json.dumps(["completed", info]))
    with pytest.raises(LlmFailed) as caught:
        asyncio.run(explain(codex.CodexModel(home)))
    assert type(caught.value) is LlmFailed and str(caught.value) == codex.FAIL


def test_SDKが再試行する通知と利用率だけでは絞らない(home: Path) -> None:
    (home / "failure").write_text(json.dumps(["retry", "rateLimitExceeded"]))
    (home / "limits").write_text(json.dumps({"primary": {"usedPercent": 100}}))
    answers(home, {"ok": True})
    assert asyncio.run(explain(codex.CodexModel(home))) == {"ok": True}


@pytest.mark.parametrize("factor", [1, 1000])
def test_使い切った枠の回復は未来のUNIX秒だけを使う(home: Path, factor: int) -> None:
    at = int(time.time()) + 3600
    (home / "failure").write_text(json.dumps(["completed", "usageLimitExceeded"]))
    (home / "limits").write_text(
        json.dumps(
            {
                "primary": {"usedPercent": 50, "resetsAt": at + 500},
                "secondary": {"usedPercent": 100, "resetsAt": at * factor},
            }
        )
    )
    with pytest.raises(LlmBusy) as caught:
        asyncio.run(explain(codex.CodexModel(home)))
    assert caught.value.resets_at == (at if factor == 1 else None)


@pytest.mark.parametrize("overloaded", [True, False])
def test_RPCで再試行上限の文だけでは混雑としない(home: Path, overloaded: bool) -> None:
    data = {"codex_error_info": "server_overloaded"} if overloaded else {}
    (home / "rpc").write_text(
        json.dumps({"code": -32000, "message": "秘密 retry limit", "data": data})
    )
    with pytest.raises(LlmFailed) as caught:
        asyncio.run(explain(codex.CodexModel(home)))
    assert isinstance(caught.value, LlmBusy) == overloaded
    assert "秘密" not in str(caught.value)


def test_混雑で半減し同じ解説を再試行して成功で一つずつ戻す(home: Path) -> None:
    failure = home / "failure"
    failure.write_text(json.dumps(["completed", "serverOverloaded"]))
    answers(home, {"ok": True})
    model = codex.CodexModel(home)
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)
        assert pool.limit == 2
        failure.write_text(json.dumps(["retry", "serverOverloaded"]))

    pool = Pool(start=4, sleep=sleep)

    async def run() -> None:
        for expected in (2, 3, 3, 3, 4):
            assert await pool.run(lambda: explain(model)) == {"ok": True}
            assert pool.limit == expected

    asyncio.run(run())
    assert waits == [20] and pool.lowest == 2


def test_回復時刻不明の枠切れは再送せず自動再開に渡す(home: Path) -> None:
    (home / "failure").write_text(json.dumps(["error", "usageLimitExceeded"]))
    model = codex.CodexModel(home)
    calls = 0

    async def ask() -> dict[str, Any]:
        nonlocal calls
        calls += 1
        return await explain(model)

    async def unexpected(_: float) -> None:
        pytest.fail("枠切れで再試行した")

    async def run() -> None:
        pool = Pool(start=1, sleep=unexpected)
        results = await asyncio.gather(pool.run(ask), pool.run(ask), return_exceptions=True)
        assert all(isinstance(r, LlmBusy) and r.resets_at is None for r in results)

    asyncio.run(run())
    assert calls == 1


def test_過負荷に別の利用枠の時刻を付けない(home: Path) -> None:
    (home / "failure").write_text(json.dumps(["completed", "serverOverloaded"]))
    (home / "limits").write_text(
        json.dumps({"primary": {"usedPercent": 100, "resetsAt": int(time.time()) + 3600}})
    )
    with pytest.raises(LlmBusy) as caught:
        asyncio.run(explain(codex.CodexModel(home)))
    assert caught.value.resets_at is None


@pytest.mark.parametrize(
    ("info", "code", "retryable"),
    [
        ("modelNotFound", "model_unavailable", False),
        ("usageLimitExceeded", "rate_limit", True),
        ("other", "unknown", False),
        ("unauthorized", "authentication", False),
        ("contextWindowExceeded", "input_too_large", False),
        (None, "idle_timeout", True),
        ({"responseStreamDisconnected": {"httpStatusCode": None}}, "network", True),
        (RuntimeError("秘密 sk-credential def source(): prompt CLI"), "unknown", False),
    ],
)
def test_codexの解説失敗API(
    home: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    info: object,
    code: str,
    retryable: bool,
) -> None:
    from fastapi.testclient import TestClient

    from tansaku.entrypoints.server.app import create_app

    if isinstance(info, RuntimeError):

        def fail(*args: Any) -> None:
            raise info

        monkeypatch.setattr(codex.CodexModel, "_run", fail)
    elif info is None:
        monkeypatch.setattr(codex, "IDLE_SECONDS", 0.2)
        (home / "block1").touch()
    else:
        (home / "failure").write_text(json.dumps(["completed", info]))
    c = TestClient(create_app(cache_dir=home.parent))
    c.put("/api/settings/provider", json={"provider": "codex"})
    sample = str(Path(__file__).parents[1] / "fixtures" / "sample_repo")
    mid = c.post("/api/maps", json={"source": sample}).json()["id"]
    url = f"/api/maps/{mid}/insights"
    c.put(url + "/consent", json={"allow": False, "provider": "codex"})
    jobs = c.app.state.insight_jobs  # type: ignore[attr-defined]
    jobs.wait()
    jobs.cancel_resume(mid)
    response = c.get(url)
    body = response.json()
    assert body["status"] == "failed" and isinstance(body["error"], str)
    assert (body["failed_step"], body["error_code"], body["retryable"]) == (
        "modules",
        code,
        retryable,
    )
    assert "秘密" not in response.text + caplog.text
