"""解説の API（ADR 0044）：許可を一度決めると裏で作り、状態と中身を返す。"""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tansaku.adapters.secrets.memory import MemoryCredentialStore
from tansaku.application.ports import LlmFailed, ToolSpec
from tansaku.application.usecases import credentials as cred
from tansaku.entrypoints.server.app import create_app

SAMPLE = str(Path(__file__).parents[1] / "fixtures" / "sample_repo")
KEY = "sk-ant-" + "api03-" + "k" * 40 + "ABCD"


class FakeArchitect:
    def __init__(self) -> None:
        self.calls = 0
        self.fail = False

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
        import json

        from tansaku.application.usecases.insight import TASK_MARK

        self.calls += 1
        if self.fail:
            raise LlmFailed("LLM が答えを返せませんでした（error_max_turns）")
        task = json.loads(prompt.split(TASK_MARK, 1)[1])
        if task["kind"] == "chapter":
            return {
                "intro": "注文を受け付ける機能です。",
                "access": "誰でも使えます。",
                "prerequisites": [],
                "steps": [
                    {
                        "step": n,
                        "summary": "この関数の要点です。",
                        "what": "この関数の働きです。",
                        "why": "",
                        "tip": "",
                    }
                    for n in task["asked"]
                ],
                "flow": "入力が保存され、結果が返ります。",
                "pitfalls": [],
                "questions": [],
            }
        if task["kind"] == "book":
            return {
                "product": {
                    "purpose": "注文を扱う API です。",
                    "problem": "手作業を減らします。",
                    "users": "店が使います。",
                },
                "use_cases": [
                    {
                        "title": "注文する",
                        "story": "品物を注文します。",
                        "entry": task["entries"][0]["id"],
                    }
                ],
                "glossary": [],
                "stack": [],
                "design": {
                    "idea": "層に分けています。",
                    "journey": "入口から保存へ進みます。",
                    "where_to_add": "入口に足します。",
                    "cautions": [],
                },
                "data": [],
            }
        if task["kind"] == "modules":
            return {
                "modules": [
                    {
                        "module": m["id"],
                        "role": "役目です",
                        "detail": "説明です。",
                        "layer": None,
                        "key_defs": [],
                    }
                    for m in task["modules"]
                ]
            }
        return {
            "overview": {"purpose": "目的です。", "how_to_read": "読み方です。", "start_at": []},
            "features": [
                {"feature": f["id"], "name": "注文の受付機能", "summary": "まとめた入口です。"}
                for f in task["features"]
            ],
        }


@pytest.fixture
def secrets() -> MemoryCredentialStore:
    s = MemoryCredentialStore()
    cred.save(s, "api_key", KEY)
    return s


@pytest.fixture
def model() -> FakeArchitect:
    return FakeArchitect()


def _client(tmp_path: Path, secrets: MemoryCredentialStore, model: FakeArchitect) -> TestClient:
    return TestClient(create_app(cache_dir=tmp_path, credentials=secrets, architect_model=model))


def _wait(client: TestClient) -> None:
    client.app.state.insight_jobs.wait()  # type: ignore[attr-defined]


def test_許可を決める前は_何も作らない(
    tmp_path: Path, secrets: MemoryCredentialStore, model: FakeArchitect
) -> None:
    c = _client(tmp_path, secrets, model)
    mid = c.post("/api/maps", json={"source": SAMPLE}).json()["id"]
    body = c.get(f"/api/maps/{mid}/insights").json()
    assert body["consent"] is None
    assert body["status"] == "idle"
    assert body["modules"] == {}
    res = c.post(f"/api/maps/{mid}/insights")
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "consent_required"
    assert model.calls == 0


def test_許可すると裏で作り_次に開いたときは自動で使い回す(
    tmp_path: Path, secrets: MemoryCredentialStore, model: FakeArchitect
) -> None:
    c = _client(tmp_path, secrets, model)
    mid = c.post("/api/maps", json={"source": SAMPLE}).json()["id"]
    res = c.put(f"/api/maps/{mid}/insights/consent", json={"allow": True})
    assert res.status_code == 200
    assert res.json()["consent"] is True
    _wait(c)
    body = c.get(f"/api/maps/{mid}/insights").json()
    assert body["status"] == "done"
    assert body["source_sent"] is True
    assert body["modules"]
    assert body["overview"]["origin"] == "llm"
    calls = model.calls

    c2 = _client(tmp_path, secrets, model)  # 立て直したサーバー
    mid2 = c2.post("/api/maps", json={"source": SAMPLE}).json()["id"]
    _wait(c2)
    body2 = c2.get(f"/api/maps/{mid2}/insights").json()
    assert body2["consent"] is True
    assert body2["status"] == "done"
    assert body2["chapters"]["done"] == body2["chapters"]["total"]  # 章の文も全部ある
    assert body2["modules"] == body["modules"]
    assert model.calls == calls


def test_認証が無ければ_409(tmp_path: Path, model: FakeArchitect) -> None:
    c = _client(tmp_path, MemoryCredentialStore(), model)
    mid = c.post("/api/maps", json={"source": SAMPLE}).json()["id"]
    c.put(f"/api/maps/{mid}/insights/consent", json={"allow": False})
    res = c.post(f"/api/maps/{mid}/insights")
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "no_credential"


def test_LLM_が落ちたら_状態に出す(
    tmp_path: Path, secrets: MemoryCredentialStore, model: FakeArchitect
) -> None:
    model.fail = True
    c = _client(tmp_path, secrets, model)
    mid = c.post("/api/maps", json={"source": SAMPLE}).json()["id"]
    c.put(f"/api/maps/{mid}/insights/consent", json={"allow": False})
    _wait(c)
    body = c.get(f"/api/maps/{mid}/insights").json()
    assert body["status"] == "failed"
    assert "error_max_turns" in body["error"]
    assert KEY not in str(body)
    steps = {s["id"]: s["status"] for s in body["steps"]}
    assert steps["consent"] == "done"
    assert steps["modules"] == "failed"
    assert steps["save"] == "waiting"


def test_作った手順を_済で返す(
    tmp_path: Path, secrets: MemoryCredentialStore, model: FakeArchitect
) -> None:
    c = _client(tmp_path, secrets, model)
    mid = c.post("/api/maps", json={"source": SAMPLE}).json()["id"]
    c.put(f"/api/maps/{mid}/insights/consent", json={"allow": False})
    _wait(c)
    body = c.get(f"/api/maps/{mid}/insights").json()
    assert [s["id"] for s in body["steps"]] == [
        "consent",
        "plan",
        "modules",
        "verify",
        "overview",
        "chapters",
        "save",
    ]
    assert all(s["status"] == "done" for s in body["steps"])
    assert "名前とつながりだけ" in body["steps"][0]["note"]


def test_教科書の章に説明と_機能の名前が付く(
    tmp_path: Path, secrets: MemoryCredentialStore, model: FakeArchitect
) -> None:
    c = _client(tmp_path, secrets, model)
    mid = c.post("/api/maps", json={"source": SAMPLE}).json()["id"]
    c.put(f"/api/maps/{mid}/insights/consent", json={"allow": True})
    _wait(c)
    body = c.get(f"/api/maps/{mid}/course").json()
    named = [p for p in body["parts"] if p["named_by"] == "llm"]
    assert named and all(p["name"].endswith("機能") for p in named)
    first = next(ch for ch in body["chapters"] if ch["kind"] == "feature")
    chapter = c.get(f"/api/maps/{mid}/course/{first['id']}").json()
    assert chapter["ai"]["origin"] == "llm"
    assert chapter["ai"]["intro"] == "注文を受け付ける機能です。"
    assert chapter["steps"][0]["ai"]["what"] == "この関数の働きです。"
    intro = c.get(f"/api/maps/{mid}/course/intro").json()
    assert intro["ai"]["product"]["purpose"] == "注文を扱う API です。"
    assert intro["ai"]["use_cases"][0]["chapter"]


def test_解説を作っているあいだは_health_が_busy_を返す(tmp_path: Path) -> None:
    import asyncio
    import threading

    c = TestClient(create_app(cache_dir=tmp_path))
    jobs = c.app.state.insight_jobs  # type: ignore[attr-defined]
    gate = threading.Event()

    async def work(progress: Any, steps: Any) -> None:
        await asyncio.to_thread(gate.wait, 5)

    jobs.start("m1", work)
    assert c.get("/api/health").json() == {"status": "ok", "busy": True}
    gate.set()
    jobs.wait()
    assert c.get("/api/health").json() == {"status": "ok", "busy": False}
