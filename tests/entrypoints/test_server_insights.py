"""解説の API（ADR 0044）：許可を一度決めると裏で作り、状態と中身を返す。"""

import json
from pathlib import Path
from typing import Any

import duckdb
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
        from tansaku.application.usecases.insight import TASK_MARK

        self.calls += 1
        if self.fail:
            raise LlmFailed(f"{KEY} CLI生出力")
        task = json.loads(prompt.split(TASK_MARK, 1)[1])
        if task["kind"] in ("chapter", "chapter_more"):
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
                "data": [
                    {
                        "class": c["id"],
                        "represents": "注文です。",
                        "fields": "品目です。",
                        "lifecycle": "入口で作ります。",
                    }
                    for c in task["classes"][:7]
                ],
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
    assert body["error"] == "解説を作れませんでした"
    assert body["error_code"] == "unknown"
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


def test_送信先を再起動後も保ち_許可と履歴を分ける(
    tmp_path: Path,
    secrets: MemoryCredentialStore,
    model: FakeArchitect,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "tansaku.adapters.llm.codex.bundled_codex_path", lambda: tmp_path / "missing"
    )
    c = _client(tmp_path, secrets, model)
    mid = c.post("/api/maps", json={"source": SAMPLE}).json()["id"]
    url = f"/api/maps/{mid}"
    c.put(url + "/insights/consent", json={"allow": True})
    _wait(c)
    assert c.get(url + "/insights").json()["modules"]
    switch = "/api/settings/provider"
    assert c.put(switch, json={"provider": "codex"}).status_code == 200
    c = _client(tmp_path, secrets, model)
    status = c.get("/api/settings/llm").json()
    assert status["provider"] == "codex" and not status["configured"]
    assert status["last4"] is None
    v = c.get(url + "/insights").json()
    assert v["consent"] is None and not v["modules"]
    assert c.put(url + "/insights/consent", json={"allow": True}).status_code == 409
    assert c.post(url + "/chat", json={"question": "古い画面"}).status_code == 409
    res = c.post(url + "/chat", json={"question": "質問", "provider": "codex"})
    assert res.json()["error"]["code"] == "no_credential"
    assert c.put(switch, json={"provider": "claude"}).json()["last4"] == "ABCD"
    assert c.get(url + "/insights").json()["modules"]


def test_Codexで解説中の切替を拒否しチャットの許可と解説を分ける(
    tmp_path: Path,
    secrets: MemoryCredentialStore,
    model: FakeArchitect,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import threading

    from tansaku.adapters.llm import codex

    entered = threading.Event()
    finish = threading.Event()
    calls: list[list[str]] = []

    class FakeCodex(FakeArchitect):
        async def ask(self, **kwargs: Any) -> str:
            assert kwargs["env"] == {}
            calls.append([t.name for t in kwargs["tools"]])
            return "Codex の答え"

        async def run(self, **kwargs: Any) -> dict[str, Any]:
            assert kwargs["env"] == {}
            assert all(t.name != "read_source" for t in kwargs["tools"])
            entered.set()
            assert finish.wait(10)
            return await super().run(**kwargs)

    fake = FakeCodex()
    monkeypatch.setattr(codex, "CodexModel", lambda _: fake)
    monkeypatch.setattr(codex, "status", lambda _: {"provider": "codex", "configured": True})
    c = _client(tmp_path, secrets, model)
    mid = c.post("/api/maps", json={"source": SAMPLE}).json()["id"]
    url = f"/api/maps/{mid}"
    switch = "/api/settings/provider"
    assert c.put(switch, json={"provider": "codex"}).status_code == 200
    assert c.delete("/api/settings/llm").status_code == 409
    question = {"question": "質問", "provider": "codex"}
    assert c.post(url + "/chat", json=question).json()["answer"] == "Codex の答え"
    assert "read_source" not in calls[-1]
    try:
        c.put(url + "/insights/consent", json={"provider": "codex", "allow": False})
        assert entered.wait(5)
        assert c.put(switch, json={"provider": "claude"}).status_code == 409
    finally:
        finish.set()
    _wait(c)
    assert model.calls == 0 and fake.calls > 0
    assert c.get(url + "/insights").json()["modules"]
    assert c.put(switch, json={"provider": "claude"}).json()["last4"] == "ABCD"
    assert c.post(url + "/chat", json=question).status_code == 409
    assert not c.get(url + "/insights").json()["modules"]
    assert c.get(url + "/insights").json()["consent"] is None
    c.put(switch, json={"provider": "codex"})
    monkeypatch.setattr(codex, "status", lambda _: {"provider": "codex", "configured": False})
    c.put(url + "/insights/consent", json={"provider": "codex", "allow": True})
    monkeypatch.setattr(codex, "status", lambda _: {"provider": "codex", "configured": True})
    assert c.post(url + "/chat", json=question).status_code == 200
    assert "read_source" in calls[-1]


@pytest.mark.parametrize("provider", ["claude", "codex"])
def test_Macの危険時は送信を待ち回復後に保存する(
    tmp_path: Path,
    secrets: MemoryCredentialStore,
    model: FakeArchitect,
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
) -> None:
    import threading
    from types import SimpleNamespace

    from tansaku.adapters import memory_pressure
    from tansaku.adapters.llm import codex
    from tansaku.application.usecases import pool

    seen = threading.Event()
    resume = threading.Event()
    reads = 0

    def read() -> int | None:
        nonlocal reads
        reads += 1
        if resume.is_set():
            return None
        if reads >= 2:
            seen.set()
        return 4

    monkeypatch.setattr(memory_pressure, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(memory_pressure, "_read", read)
    monkeypatch.setattr(pool, "POLL", 0.01)
    monkeypatch.setattr(codex, "CodexModel", lambda _: model)
    monkeypatch.setattr(codex, "status", lambda _: {"provider": "codex", "configured": True})
    c = _client(tmp_path, secrets, model)
    mid = c.post("/api/maps", json={"source": SAMPLE}).json()["id"]
    if provider == "codex":
        assert c.put("/api/settings/provider", json={"provider": provider}).status_code == 200
    url = f"/api/maps/{mid}/insights"
    try:
        assert (
            c.put(url + "/consent", json={"provider": provider, "allow": False}).status_code == 200
        )
        assert seen.wait(3) and model.calls == 0
    finally:
        resume.set()
        _wait(c)
    result = c.get(url).json()
    assert result["status"] == "done" and result["modules"] and model.calls > 0


def test_分割章の未確認名を後続の本文と一緒に返す(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tansaku.adapters.store.memory import MemoryInsightStore
    from tansaku.application.usecases import narrator
    from tansaku.application.usecases.course import course
    from tansaku.entrypoints.composition import index

    monkeypatch.setattr(narrator, "MAX_ASKED", 1)
    (tmp_path / "demo.py").write_text(
        "from fastapi import FastAPI\napp = FastAPI()\n"
        "@app.get('/')\ndef start():\n    return finish()\n"
        "def finish():\n    return 1\n"
    )
    store = MemoryInsightStore()
    c = TestClient(create_app(insight_store=store))
    repo = str(tmp_path)
    mid = c.post("/api/maps", json={"source": repo}).json()["id"]
    chapters = c.get(f"/api/maps/{mid}/course").json()["chapters"]
    ch = next(ch for ch in chapters if ch["kind"] == "feature")
    # 旧形式でも、対象の材料と関数を照合できる文だけを使う（ADR 0106）。
    graph = index(tmp_path)
    book = course(graph)
    head, more = narrator.chapter_parts(
        book.chapter(ch["id"]), None, None, course_=book, code_map=graph
    )
    store.set_consent(repo, False)
    store.put(
        "chapter",
        narrator._key(repo, f"chapter:{ch['entry']}"),
        narrator._digest(head, False),
        {"intro": "入口です。", "steps": [], "unverified": []},
    )
    store.put(
        "chapter_more",
        narrator._more_key(repo, ch["entry"], 2),
        narrator._digest(more, False),
        {
            "steps": [
                {"step": 2, "node_id": "demo.finish", "what": "後続です。", "why": "", "tip": ""}
            ],
            "unverified": ["Later"],
        },
    )
    chapter = c.get(f"/api/maps/{mid}/course/{ch['id']}").json()
    assert chapter["steps"][1]["ai"]["what"] == "後続です。"
    assert chapter["ai"]["unverified"] == ["Later"]
    assert chapter["ai"]["previous"]
    store.set_consent(repo, True)
    assert "ai" not in c.get(f"/api/maps/{mid}/course/{ch['id']}").json()


@pytest.mark.parametrize("platform", ["linux", "darwin"])
@pytest.mark.parametrize("cancel", [False, True])
def test_並行する章のパート進捗と中断後の再開(
    monkeypatch: pytest.MonkeyPatch,
    secrets: MemoryCredentialStore,
    cancel: bool,
    platform: str,
) -> None:
    import asyncio
    import threading
    from types import SimpleNamespace

    from tansaku.adapters import memory_pressure
    from tansaku.application.usecases import narrator, pool
    from tansaku.application.usecases.insight import TASK_MARK

    monkeypatch.setattr(memory_pressure, "sys", SimpleNamespace(platform=platform))
    sampled = threading.Event()
    level: int | None = 1
    previous = level
    lock = threading.Lock()

    def read() -> int | None:
        nonlocal previous
        with lock:
            if previous == level:
                sampled.set()
            previous = level
            return previous

    monkeypatch.setattr(pool, "POLL", 0.01)
    monkeypatch.setattr(memory_pressure, "_read", read)
    monkeypatch.setattr(narrator, "MAX_ASKED", 1)
    chapter_repo = Path(SAMPLE).parent / "chapter_parts"
    release = threading.Event()
    both = threading.Event()

    class Paused(FakeArchitect):
        paused = 0
        attempts = 0
        resumed = False

        async def run(self, **kw: Any) -> dict[str, Any]:
            task = json.loads(kw["prompt"].split(TASK_MARK, 1)[1])
            if task.get("part") == 7:
                self.attempts += 1
                if self.attempts == 1:
                    return {"steps": []}  # 検証で再試行する
            if task.get("part") == 18 or task.get("chapter") == "GET /short":
                self.paused += 1
                if self.paused % 2 == 0:
                    both.set()
                assert await asyncio.to_thread(release.wait, 10)
                if not self.resumed:
                    if cancel:
                        raise asyncio.CancelledError
                    raise LlmFailed("中断")
            return await super().run(**kw)

    model = Paused()
    c = TestClient(create_app(credentials=secrets, architect_model=model))
    mid = c.post("/api/maps", json={"source": str(chapter_repo)}).json()["id"]
    url = f"/api/maps/{mid}/insights"
    chapters = c.get(f"/api/maps/{mid}/course").json()["chapters"]
    ids = {ch["title"]: ch["id"] for ch in chapters}
    for resumed in (False, True):
        model.resumed = resumed
        both.clear()
        release.clear()
        try:
            if resumed:
                assert c.post(url).is_success
            else:
                assert c.put(url + "/consent", json={"allow": False}).is_success
            assert both.wait(5)
            assert model.attempts == 2  # 再開時も保存済みのパートは頼まない
            body = c.get(url).json()
            step = body["steps"][5]
            assert body["chapters"] is None
            assert (step["done"], step["total"]) == (1, 3)
            mac = platform == "darwin"
            assert step["concurrency"] == {
                "running": 2,
                "waiting": 0,
                "limit": 4 if mac else 32,
                "ai_limit": 32,
                "memory_limit": 4 if mac else None,
                "memory_pressure": "normal" if mac else "unsupported",
                "reason": "ramping_up" if mac else "no_waiting",
            }
            if mac:
                for next_level, state, limit, reason in [
                    (4, "critical", 0, "memory"),
                    (None, "unknown", 1, "memory"),
                    (1, "normal", 1, "recovering"),
                ]:
                    with lock:
                        level = next_level
                        sampled.clear()
                    assert sampled.wait(3)
                    current = c.get(url).json()["steps"][5]["concurrency"]
                    assert current["memory_pressure"] == state
                    assert current["limit"] == limit
                    assert current["reason"] == reason
                    assert current["running"] == 2  # 縮小前の送信は続く
            assert sorted(step["active_chapters"], key=lambda row: row["title"]) == [
                {"id": ids["GET /long"], "title": "GET /long", "done": 17, "total": 18},
                {"id": ids["GET /short"], "title": "GET /short", "done": 0, "total": 1},
            ]
        finally:
            release.set()
            _wait(c)
        body = c.get(url).json()
        assert body["status"] == ("done" if resumed else "failed")
        assert "concurrency" not in body["steps"][5]
        if resumed:
            assert not {"failed_step", "error_code", "retryable"}.intersection(body)
        else:
            assert body["failed_step"] == "chapters"
        assert body["steps"][5]["active_chapters"] == []
        assert body["steps"][5]["done"] == (3 if resumed else 1)


@pytest.mark.parametrize("invalid", [{}, {"steps": []}], ids=["missing", "empty"])
def test_分割章の検証失敗後に再起動して不足分だけを解説する(
    tmp_path: Path,
    secrets: MemoryCredentialStore,
    monkeypatch: pytest.MonkeyPatch,
    invalid: dict[str, Any],
) -> None:
    from tansaku.application.usecases import narrator
    from tansaku.application.usecases.insight import TASK_MARK

    # GET /long の 18 ステップを 3 分割し、前後が保存されたまま中央だけ欠けさせる。
    monkeypatch.setattr(narrator, "MAX_ASKED", 6)
    repo = Path(SAMPLE).parent / "chapter_parts"

    class RecordingArchitect(FakeArchitect):
        def __init__(self, phase: str) -> None:
            super().__init__()
            self.phase = phase
            self.sent: list[tuple[str, str, int, list[int]]] = []

        async def run(self, **kw: Any) -> dict[str, Any]:
            task = json.loads(kw["prompt"].split(TASK_MARK, 1)[1])
            part = task.get("part", 1)
            self.sent.append((task["kind"], task.get("chapter", ""), part, task.get("asked", [])))
            answer = await super().run(**kw)
            if self.phase == "初回" and part == 2:
                return invalid
            for step in answer.get("steps", []):
                step["what"] = f"{self.phase}の解説その{step['step']}です。"
            return answer

    def explanations(client: TestClient, url: str) -> list[str | None]:
        steps = client.get(url).json()["steps"]
        return [s["ai"]["what"] if s.get("ai") else None for s in steps]

    first = RecordingArchitect("初回")
    missing = ("chapter_more", "GET /long", 2, list(range(7, 13)))
    saved = [f"初回の解説その{i}です。" for i in range(1, 19)]
    partial = saved[:6] + [None] * 6 + saved[12:]
    with _client(tmp_path, secrets, first) as c:
        mid = c.post("/api/maps", json={"source": str(repo)}).json()["id"]
        url = f"/api/maps/{mid}/insights"
        course = f"/api/maps/{mid}/course"
        chapters = c.get(course).json()["chapters"]
        ids = {ch["title"]: ch["id"] for ch in chapters}
        long_url = f"{course}/{ids['GET /long']}"
        short_url = f"{course}/{ids['GET /short']}"
        assert c.put(url + "/consent", json={"allow": False}).is_success
        _wait(c)
        chapters_sent = [row for row in first.sent if row[0] in ("chapter", "chapter_more")]
        assert sorted(chapters_sent) == [
            ("chapter", "GET /long", 1, list(range(1, 7))),
            ("chapter", "GET /short", 1, [1]),
            missing,
            missing,
            ("chapter_more", "GET /long", 3, list(range(13, 19))),
        ]
        assert c.get(url).json()["status"] == "partial"
        assert explanations(c, long_url) == partial

    resumed = RecordingArchitect("再開")
    with _client(tmp_path, secrets, resumed) as c:
        body = c.get(url).json()
        assert body["status"] == "partial"
        assert body["chapters"] == {"done": 2, "total": 3}
        step = next(s for s in body["steps"] if s["id"] == "chapters")
        assert step["status"] != "running"
        assert step.get("active_chapters", []) == []
        assert explanations(c, long_url) == partial
        assert explanations(c, short_url) == [saved[0]]
        assert resumed.sent == []

        assert c.post(url).is_success
        _wait(c)
        assert resumed.sent == [missing]
        body = c.get(url).json()
        assert body["status"] == "done"
        assert body["chapters"] == {"done": 3, "total": 3}
        assert next(s for s in body["steps"] if s["id"] == "chapters")["active_chapters"] == []
        restored = [f"再開の解説その{i}です。" for i in range(7, 13)]
        assert explanations(c, long_url) == saved[:6] + restored + saved[12:]
        assert explanations(c, short_url) == [saved[0]]


@pytest.mark.parametrize("part,cached", [(1, False), (2, False), (1, True), (2, True)])
def test_空の章パートは再起動後も不足分として扱う(
    tmp_path: Path,
    secrets: MemoryCredentialStore,
    monkeypatch: pytest.MonkeyPatch,
    part: int,
    cached: bool,
) -> None:
    from tansaku.application.usecases import narrator
    from tansaku.application.usecases.insight import TASK_MARK

    monkeypatch.setattr(narrator, "MAX_ASKED", 6)
    repo = Path(SAMPLE).parent / "chapter_parts"
    kind = "chapter" if part == 1 else "chapter_more"
    asked = list(range(1, 7)) if part == 1 else list(range(7, 13))

    class Model(FakeArchitect):
        def __init__(self, empty: bool) -> None:
            super().__init__()
            self.empty = empty
            self.sent: list[list[int]] = []

        async def run(self, **kw: Any) -> dict[str, Any]:
            task = json.loads(kw["prompt"].split(TASK_MARK, 1)[1])
            answer = await super().run(**kw)
            if task.get("chapter") == "GET /long":
                self.sent.append(task["asked"])
                if self.empty and task["asked"] == asked:
                    answer["steps"] = []
            return answer

    first = Model(empty=not cached)
    with _client(tmp_path, secrets, first) as c:
        mid = c.post("/api/maps", json={"source": str(repo)}).json()["id"]
        url = f"/api/maps/{mid}/insights"
        course = f"/api/maps/{mid}/course"
        chapters = c.get(course).json()["chapters"]
        ch = next(ch for ch in chapters if ch["title"] == "GET /long")
        chapter_url = f"{course}/{ch['id']}"
        assert c.put(url + "/consent", json={"allow": False}).is_success
        _wait(c)
        assert first.sent.count(asked) == (1 if cached else 2)

    # 旧版の保存結果を再現する。実際の鍵・指紋と先頭の導入はそのまま残す。
    with duckdb.connect(str(tmp_path / "maps.duckdb")) as db:
        suffix = f"chapter:{ch['entry']}" + ("" if part == 1 else f"#{part}")
        rows = db.execute(
            "SELECT key, payload FROM insights WHERE kind = ? AND ends_with(key, ?)",
            [kind, suffix],
        ).fetchall()
        if cached:
            ((key, raw),) = rows
            payload = json.loads(raw)
            assert [s["step"] for s in payload["steps"]] == asked
            payload["steps"] = []
            db.execute(
                "UPDATE insights SET payload = ? WHERE kind = ? AND key = ?",
                [json.dumps(payload), kind, key],
            )
        else:
            assert rows == []

    resumed = Model(empty=False)
    with _client(tmp_path, secrets, resumed) as c:
        body = c.get(url).json()
        assert body["status"] == "partial"
        assert body["chapters"] == {"done": 2, "total": 3}
        if cached:
            chapter = c.get(chapter_url).json()
            assert chapter["ai"]["intro"] == "注文を受け付ける機能です。"
            assert [s["order"] for s in chapter["steps"] if not s.get("ai")] == asked
        assert c.post(url).is_success
        _wait(c)
        assert resumed.calls == 1
        assert resumed.sent == [asked]
        assert c.get(url).json()["status"] == "done"
        assert all(s.get("ai") for s in c.get(chapter_url).json()["steps"])


@pytest.mark.parametrize(
    ("status", "code", "retryable"),
    [
        (401, "authentication", False),
        (413, "input_too_large", False),
        (RuntimeError, "unknown", False),
        (ConnectionResetError, "network", True),
        (429, "rate_limit", True),
        (503, "unknown", True),
    ],
)
def test_解説失敗の公開情報(
    tmp_path: Path,
    secrets: MemoryCredentialStore,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    status: int | type[Exception],
    code: str,
    retryable: bool,
) -> None:
    from collections.abc import AsyncIterator

    from claude_agent_sdk import ResultMessage

    from tansaku.adapters.llm import agent_sdk
    from tansaku.application.usecases import pool

    secret = KEY + " def source(): prompt CLI modelNotFound"

    async def query(**kwargs: Any) -> AsyncIterator[Any]:
        if not isinstance(status, int):
            raise status(secret)
        yield ResultMessage(
            subtype=secret,
            duration_ms=1,
            duration_api_ms=1,
            is_error=True,
            num_turns=1,
            session_id="s",
            result=secret,
            api_error_status=status,
        )

    monkeypatch.setattr(pool, "TRIES", 1)
    monkeypatch.setattr(pool, "WAIT", 0)
    monkeypatch.setattr(agent_sdk, "query", query)
    c = TestClient(create_app(cache_dir=tmp_path, credentials=secrets))
    mid = c.post("/api/maps", json={"source": SAMPLE}).json()["id"]
    url = f"/api/maps/{mid}/insights"
    c.put(url + "/consent", json={"allow": False})
    _wait(c)
    c.app.state.insight_jobs.cancel_resume(mid)  # type: ignore[attr-defined]
    response = c.get(url)
    body = response.json()
    assert body["status"] == "failed" and isinstance(body["error"], str)
    assert (body["failed_step"], body["error_code"], body["retryable"]) == (
        "modules",
        code,
        retryable,
    )
    for marker in [KEY, "def source", "prompt CLI", "modelNotFound"]:
        assert marker not in response.text + caplog.text


def test_他の組が検証済みでも失敗した生成手順を返す(
    secrets: MemoryCredentialStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tansaku.application.usecases import insight

    monkeypatch.setattr(insight, "BATCH", 1)

    class Mixed(FakeArchitect):
        async def run(self, **kwargs: Any) -> dict[str, Any]:
            if self.calls:
                raise LlmFailed(KEY)
            return await super().run(**kwargs)

    c = TestClient(create_app(credentials=secrets, architect_model=Mixed()))
    mid = c.post("/api/maps", json={"source": SAMPLE}).json()["id"]
    url = f"/api/maps/{mid}/insights"
    c.put(url + "/consent", json={"allow": False})
    _wait(c)
    assert c.get(url).json()["failed_step"] == "modules"


def test_章のAI再試行待ちをメモリの初期上限と区別する(
    monkeypatch: pytest.MonkeyPatch, secrets: MemoryCredentialStore
) -> None:
    import asyncio
    import threading

    from tansaku.adapters import memory_pressure
    from tansaku.application.ports import LlmBusy
    from tansaku.application.usecases import insight, pool

    sleeping = threading.Event()
    resume = threading.Event()

    async def wait(_: float) -> None:
        sleeping.set()
        assert await asyncio.to_thread(resume.wait, 5)

    class BusyBook(FakeArchitect):
        attempts = 0

        async def run(self, **kw: Any) -> dict[str, Any]:
            task = json.loads(kw["prompt"].split(insight.TASK_MARK, 1)[1])
            if task["kind"] == "book":
                self.attempts += 1
                if self.attempts == 1:
                    raise LlmBusy("混雑")
            return await super().run(**kw)

    monkeypatch.setattr(memory_pressure, "reader", lambda: lambda: 1)
    monkeypatch.setattr(insight, "Pool", lambda: pool.Pool(sleep=wait))
    model = BusyBook()
    c = TestClient(create_app(credentials=secrets, architect_model=model))
    mid = c.post("/api/maps", json={"source": SAMPLE}).json()["id"]
    url = f"/api/maps/{mid}/insights"
    try:
        assert c.put(url + "/consent", json={"allow": False}).is_success
        assert sleeping.wait(5)
        status = c.get(url).json()["steps"][5]["concurrency"]
        assert status["reason"] == "ai"
        assert status["waiting"] >= 1
        assert status["ai_limit"] == 16 and status["limit"] == 4
    finally:
        resume.set()
        _wait(c)
    assert model.attempts == 2
    assert "concurrency" not in c.get(url).json()["steps"][5]


def test_全再生成と件数(
    tmp_path: Path, secrets: MemoryCredentialStore, model: FakeArchitect
) -> None:
    c = _client(tmp_path, secrets, model)
    mid = c.post("/api/maps", json={"source": SAMPLE}).json()["id"]
    url = f"/api/maps/{mid}/insights"
    c.put(url + "/consent", json={"allow": False})
    _wait(c)
    n = model.calls
    assert n > 0
    for force in (False, True):
        assert c.post(url, params={"force": force}).is_success
        _wait(c)
        assert c.get(url).json()["generation"] == {
            "generated": n if force else 0,
            "reused": 0 if force else n,
        }
        assert model.calls == (2 if force else 1) * n


def test_再起動後にモデルが違えば前の解説を完了扱いにしない(
    tmp_path: Path,
    secrets: MemoryCredentialStore,
    model: FakeArchitect,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tansaku.adapters.llm import agent_sdk

    with _client(tmp_path, secrets, model) as c:
        mid = c.post("/api/maps", json={"source": SAMPLE}).json()["id"]
        url = f"/api/maps/{mid}"
        c.put(url + "/insights/consent", json={"allow": True})
        _wait(c)
        assert c.get(url + "/course/intro").json()["ai"]
    monkeypatch.setattr(agent_sdk, "MODEL", "changed")
    with _client(tmp_path, secrets, model) as c:
        body = c.get(url + "/insights").json()
        assert body["modules"] == {} and body["overview"] is None
        assert body["chapters"]["done"] == 0
        assert not c.get(url + "/course/intro").json().get("ai")


@pytest.mark.parametrize("fail_at", ["chapter", "overview"])
def test_最終照合の失敗後も分割章を再利用し保存まで完了する(
    tmp_path: Path, secrets: MemoryCredentialStore, monkeypatch: pytest.MonkeyPatch, fail_at: str
) -> None:
    from tansaku.application.usecases import effects, narrator
    from tansaku.application.usecases.insight import TASK_MARK

    monkeypatch.setattr(narrator, "MAX_ASKED", 1)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "demo.py").write_text(
        "from fastapi import FastAPI\napp = FastAPI()\n"
        "@app.get('/')\ndef start():\n    return submit()\n"
        "def submit():\n    return place()\n"
        "def place():\n    return save()\n"
        "def save():\n    return 1\n"
    )

    class Model(FakeArchitect):
        async def run(self, **kw: Any) -> dict[str, Any]:
            task = json.loads(kw["prompt"].split(TASK_MARK, 1)[1])
            answer = await super().run(**kw)
            if task["kind"] == "chapter_more" and task["part"] == 2:
                answer["steps"][0]["what"] = "注文を受けます。`place` が保存します。"
            return answer

    def fail(*args: Any) -> None:
        raise RuntimeError(KEY + " 非公開の本文")

    model = Model()
    cache = tmp_path / "cache"
    with _client(cache, secrets, model) as c, monkeypatch.context() as patch:
        patch.setattr(effects.Consistency, fail_at, fail)
        mid = c.post("/api/maps", json={"source": str(repo)}).json()["id"]
        url = f"/api/maps/{mid}/insights"
        course = f"/api/maps/{mid}/course"
        chapter = next(ch for ch in c.get(course).json()["chapters"] if ch["kind"] == "feature")
        detail = f"{course}/{chapter['id']}"
        assert c.put(url + "/consent", json={"allow": True}).is_success
        _wait(c)
        body = c.get(url).json()
        assert body["failed_step"] == "chapters" and body["retryable"] is False
        assert body["steps"][-1]["status"] == "waiting"
        assert body["chapters"] == {"done": 2, "total": 2}
        assert KEY not in str(body) and "非公開の本文" not in str(body)
        assert all(s.get("ai") for s in c.get(detail).json()["steps"])
        assert body["steps"][-2]["note"] == (
            "章の最終照合" if fail_at == "chapter" else "概要の最終照合"
        )

    resumed = FakeArchitect()
    with _client(cache, secrets, resumed) as c:
        for _ in range(2):
            assert c.post(url).is_success
            _wait(c)
            body = c.get(url).json()
            assert resumed.calls == 0
            assert body["status"] == "done"
            assert body["steps"][-1]["id"] == "save"
            assert all(s["status"] == "done" for s in body["steps"])
            assert c.get(detail).json()["steps"][1]["ai"]["what"] == "注文を受けます。"


def test_補助入口を外して戻しても保存した章を再送しない(
    tmp_path: Path, secrets: MemoryCredentialStore
) -> None:
    from tansaku.application.usecases.insight import TASK_MARK

    tasks: list[dict[str, Any]] = []

    class Recorder(FakeArchitect):
        async def run(self, **kw: Any) -> dict[str, Any]:
            tasks.append(json.loads(kw["prompt"].split(TASK_MARK, 1)[1]))
            return await super().run(**kw)

    root = tmp_path / "repo"
    scripts = root / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "build_docs_data.py").write_text(
        "def make_docs(): return 'PRIVATE_DOCS'\nif __name__ == '__main__': make_docs()\n"
    )
    (root / "product.py").write_text("def run(): return 1\nif __name__ == '__main__': run()\n")
    model = Recorder()
    c = _client(tmp_path, secrets, model)
    url = "/api/maps/" + c.post("/api/maps", json={"source": str(root)}).json()["id"]
    api = url + "/insights"
    assert c.post(api).status_code == 409
    choice = c.get(api).json()["scripts"]
    assert not choice["pending"] and len(choice["items"]) == 1
    script = choice["items"][0]["id"]
    assert choice["excluded"] == [script] and choice["chapters"] == 1
    full = c.get(url + "/course").json()
    assert len([ch for ch in full["chapters"] if ch["kind"] == "feature"]) == 2
    path = "scripts/build_docs_data.py"
    place = {"file": path, "scope": "", "offset": 1, "digest": "a" * 64}
    for key, value in [
        ("course.read", ["f1", "f2"]),
        ("reading.places", {"bookmarks": [place], "history": [place]}),
    ]:
        assert c.put(url + "/progress/" + key, json={"value": value}).is_success
    progress = c.get(url + "/progress").json()
    source = c.get(url + "/source", params={"file": path})
    assert source.is_success

    def choose(excluded: list[str]) -> dict[str, Any]:
        tasks.clear()
        body = {"excluded": excluded}
        assert c.put(api + "/scripts?preview=true", json=body).is_success
        saved = c.put(api + "/scripts", json=body).json()
        _wait(c)
        assert not tasks
        if saved["consent"] is None:
            assert c.put(api + "/consent", json={"allow": True}).is_success
        else:
            assert c.post(api).is_success
        _wait(c)
        result: dict[str, Any] = c.get(api).json()
        assert result["status"] == "done"
        assert result["steps"][-1]["status"] == "done"
        assert c.get(url + "/progress").json() == progress
        assert c.get(url + "/source", params={"file": path}).json() == source.json()
        return result

    assert choose([])["generation"] == {"generated": 6, "reused": 0}
    less = choose([script])
    assert less["scripts"]["chapters"] == 1
    assert less["chapters"]["done"] == less["chapters"]["total"] == 2
    assert not any(t["kind"].startswith("chapter") for t in tasks)
    assert "make_docs" not in str(tasks) and "PRIVATE_DOCS" not in str(tasks)
    assert less["generation"] == {"generated": 2, "reused": 2}
    for ch in full["chapters"]:
        if ch["kind"] == "feature":
            view = c.get(url + "/course/" + ch["id"]).json()
            assert view["title"] == ch["title"] and view["ai"]["intro"]
    c = _client(tmp_path, secrets, model)
    tasks.clear()
    c.post("/api/maps", json={"source": str(root)})
    _wait(c)
    assert not tasks
    saved = c.get(api).json()["scripts"]
    assert not saved["pending"] and saved["excluded"] == [script]
    assert choose([script])["generation"] == {"generated": 0, "reused": 4}
    assert choose([])["generation"] == {"generated": 0, "reused": 6}
    assert not tasks


def test_資料のない補助入口だけでも保留して戻せる(
    tmp_path: Path, secrets: MemoryCredentialStore, model: FakeArchitect
) -> None:
    root = tmp_path / "sample"
    (root / "scripts").mkdir(parents=True)
    (root / "scripts/build.py").write_text(
        "def main(): return 1\nif __name__ == '__main__': main()\n"
    )
    c = _client(tmp_path, secrets, model)
    url = "/api/maps/" + c.post("/api/maps", json={"source": str(root)}).json()["id"]
    api = url + "/insights"
    (item,) = c.get(api).json()["scripts"]["items"]
    body = {"excluded": [item["id"]]}
    assert c.put(api + "/scripts?preview=true", json=body).json()["steps"] == 0
    assert c.get(api).json()["scripts"]["empty"]
    assert c.put(api + "/scripts", json=body).json()["scripts"]["empty"]
    c.put(api + "/consent", json={"allow": False})
    _wait(c)
    assert model.calls == 0
    assert c.post(api + "?force=true").status_code == 409
    assert c.put(api + "/scripts", json={"excluded": []}).is_success
    _wait(c)
    assert model.calls == 0
    assert c.post(api).is_success
    _wait(c)
    assert c.get(api).json()["chapters"] == {"done": 2, "total": 2}


def test_除外専用の本文を道具にも渡さず分割章の不足だけ再開(
    tmp_path: Path, secrets: MemoryCredentialStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil

    from tansaku.application.usecases import narrator
    from tansaku.application.usecases.insight import TASK_MARK

    monkeypatch.setattr(narrator, "MAX_ASKED", 6)
    root = shutil.copytree(Path(SAMPLE).parent / "chapter_parts", tmp_path / "repo")
    (root / "scripts").mkdir()
    path = "scripts/build_docs_data.py"
    (root / path).write_text(
        "def make_docs(): return 'PRIVATE_DOCS'\nif __name__ == '__main__': make_docs()\n"
    )
    sent: list[tuple[str, int]] = []
    checked: list[str] = []

    class Interrupted(FakeArchitect):
        async def run(self, **kw: Any) -> dict[str, Any]:
            task = json.loads(kw["prompt"].split(TASK_MARK, 1)[1])
            assert not any(
                name in str(task) for name in ("make_docs", "PRIVATE_DOCS", "build_docs_data")
            )
            for tool in kw["tools"]:
                if tool.name == "read_source":
                    assert "error" in tool.run({"file": path})
                    checked.append(tool.name)
            part = task.get("part", 1)
            sent.append((task["kind"], part))
            if part == 2 and self.fail:
                return {}
            return await FakeArchitect().run(**kw)

    model = Interrupted()
    model.fail = True
    c = _client(tmp_path, secrets, model)
    url = "/api/maps/" + c.post("/api/maps", json={"source": str(root)}).json()["id"]
    api = url + "/insights"
    (item,) = c.get(api).json()["scripts"]["items"]
    assert c.put(api + "/scripts", json={"excluded": ["product"]}).status_code == 409
    assert c.get(api).json()["scripts"]["excluded"] == [item["id"]]
    assert not sent
    c.put(api + "/consent", json={"allow": True})
    _wait(c)
    assert checked
    assert c.get(api).json()["chapters"] == {"done": 2, "total": 3}
    sent.clear()
    model.fail = False
    assert c.post(api).is_success
    _wait(c)
    assert sent == [("chapter_more", 2)]
    result = c.get(api).json()
    assert result["steps"][5]["done"] == result["steps"][5]["total"] == 3
    assert result["steps"][6]["status"] == "done"


def _insert_insights(con: duckdb.DuckDBPyConnection, key: str, rows: list[list[Any]]) -> None:
    con.executemany(
        "INSERT INTO insights VALUES (?,?,?,?)",
        [
            (kind, key + "\0" + name, digest, json.dumps(payload))
            for kind, name, digest, payload in rows
        ],
    )


def test_旧版の本文ありCodexを再起動後も読むだけで復元する(
    tmp_path: Path,
    secrets: MemoryCredentialStore,
    model: FakeArchitect,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tansaku.adapters.llm import codex
    from tansaku.application.usecases import indexing, narrator, narrator_prompt

    monkeypatch.setattr(indexing, "SCHEMA_VERSION", 8)
    # 認可の根拠が加わる前の先頭は 8590 バイト。現行は 8697 で圧縮が必要。
    monkeypatch.setattr(narrator_prompt, "PROMPT_LIMIT", 8650)

    monkeypatch.setattr(narrator, "MAX_ASKED", 6)
    monkeypatch.setattr(codex, "CodexModel", lambda _: model)
    monkeypatch.setattr(codex, "status", lambda _: {"provider": "codex", "configured": False})
    fixtures = Path(SAMPLE).parent
    with _client(tmp_path, secrets, model) as c:
        mid = c.post("/api/maps", json={"source": str(fixtures / "chapter_parts")}).json()["id"]
        url = f"/api/maps/{mid}"
        c.put("/api/settings/provider", json={"provider": "codex"})
        c.put(url + "/insights/consent", json={"provider": "codex", "allow": True})
    # 1d0af3aa の FakeArchitect で作った行。環境ごとに違うリポジトリの鍵だけを置換する。
    rows = json.loads((fixtures / "insights-1d0af3aa.json").read_text())
    db = str(tmp_path / "maps.duckdb")
    with duckdb.connect(db) as con:
        ((repo,),) = con.execute("SELECT repo FROM sources").fetchall()
        con.execute("UPDATE entry_points SET route_name = NULL")
        _insert_insights(con, "codex:" + repo, rows)
        before = con.execute("SELECT * FROM insights ORDER BY kind,key").fetchall()
    for _ in range(2):
        with _client(tmp_path, secrets, model) as c:
            c.put("/api/settings/provider", json={"provider": "codex"})
            body = c.get(url + "/insights").json()
            assert body["progress"]["done"] == body["chapters"]["done"] == 0
            assert body["overview"]["previous"] and body["modules"]["main"]["previous"]
            assert c.get(url + "/course/intro").json()["ai"]["previous"]
            chapter = c.get(url + "/course/f2").json()
            assert chapter["ai"]["previous"] and "誰でも" not in chapter["ai"]["access"]
            assert len(chapter["steps"]) == 18 and all(s["ai"]["what"] for s in chapter["steps"])
            c.put("/api/settings/provider", json={"provider": "claude"})
            assert not c.get(url + "/course/f2").json().get("ai")
    assert model.calls == 0
    with duckdb.connect(db) as con:
        assert before == con.execute("SELECT * FROM insights ORDER BY kind,key").fetchall()
        # 先頭の番号が同じでも、関数が異なる、または分からない文は結び付けない。
        head = next(
            payload
            for kind, name, _, payload in rows
            if kind == "chapter" and name.endswith("long_route")
        )
        head["steps"][0]["node_id"] = "main.short_route"
        del head["steps"][1]["node_id"]
        con.execute(
            "UPDATE insights SET payload=? WHERE kind='chapter' AND ends_with(key,'long_route')",
            [json.dumps(head)],
        )
        con.execute("DELETE FROM insights WHERE kind='chapter_more' AND ends_with(key,'#2')")
        con.execute(
            "UPDATE insights SET payload=?, digest='unknown' WHERE ends_with(key,'short_route')",
            [json.dumps({"intro": "別の版の処理です。", "steps": []})],
        )
    with _client(tmp_path, secrets, model) as c:
        c.put("/api/settings/provider", json={"provider": "codex"})
        assert "ai" not in c.get(url + "/course/f1").json()
        steps = c.get(url + "/course/f2").json()["steps"]
        assert [s["order"] for s in steps if not s.get("ai")] == [1, 2, *range(7, 13)]
        c.put(url + "/insights/consent", json={"provider": "codex", "allow": False})
        assert not c.get(url + "/insights").json()["modules"]
        assert "ai" not in c.get(url + "/course/f2").json()
    assert model.calls == 0


def test_指示更新後の共通処理と世代を分ける(
    tmp_path: Path,
    secrets: MemoryCredentialStore,
    model: FakeArchitect,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tansaku.application.usecases import narrator_prompt

    with _client(tmp_path, secrets, model) as c:
        mid = c.post("/api/maps", json={"source": SAMPLE}).json()["id"]
        url = f"/api/maps/{mid}"
        c.put(url + "/insights/consent", json={"allow": True})
        _wait(c)
        course_url = url + "/course"
        chapters = [
            course_url + "/" + ch["id"]
            for ch in c.get(course_url).json()["chapters"]
            if ch["kind"] == "feature"
        ]
        before = [c.get(path).json()["steps"] for path in chapters]
        assert any(s.get("ai", {}).get("recap") for steps in before for s in steps)
    count = model.calls
    monkeypatch.setattr(narrator_prompt, "SYSTEM", "別の指示")
    with _client(tmp_path, secrets, model) as c:
        for path, expected in zip(chapters, before, strict=True):
            chapter = c.get(path).json()
            assert chapter["ai"]["previous"]
            assert chapter["steps"] == expected
        assert model.calls == count
    with duckdb.connect(str(tmp_path / "maps.duckdb")) as con:
        ((repo,),) = con.execute("SELECT repo FROM sources").fetchall()
        con.execute(
            "INSERT INTO insights VALUES ('generation', ?, 'v1', ?)",
            [repo + "\0generation", '{"id":"other"}'],
        )
    with _client(tmp_path, secrets, model) as c:
        assert not c.get(url + "/insights").json()["modules"]
        assert all("ai" not in c.get(path).json() for path in chapters)
        assert model.calls == count


def test_旧版の全件を読みながら次の生成だけ補助入口を外す(
    tmp_path: Path,
    secrets: MemoryCredentialStore,
    model: FakeArchitect,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tansaku.adapters.llm import codex
    from tansaku.application.usecases import indexing

    monkeypatch.setattr(indexing, "SCHEMA_VERSION", 8)
    monkeypatch.setattr(codex, "CodexModel", lambda _: model)
    monkeypatch.setattr(codex, "status", lambda _: {"provider": "codex", "configured": True})
    root = tmp_path / "sample"
    (root / "scripts").mkdir(parents=True)
    (root / "product.py").write_text(
        "def run():\n    return 1\n\nif __name__ == '__main__':\n    run()\n"
    )
    (root / "scripts/build_docs.py").write_text(
        "def docs():\n    return 'DOCS_ONLY'\n\nif __name__ == '__main__':\n    docs()\n"
    )
    with _client(tmp_path, secrets, model) as c:
        mid = c.post("/api/maps", json={"source": str(root)}).json()["id"]
        c.put("/api/settings/provider", json={"provider": "codex"})
    # 1d0af3aa の本文ありの偽 Codex が生成した全件の保存行。
    rows = json.loads((Path(SAMPLE).parent / "scripts-1d0af3aa.json").read_text())
    db = str(tmp_path / "maps.duckdb")
    with duckdb.connect(db) as con:
        ((repo,),) = con.execute("SELECT repo FROM sources").fetchall()
        key = "codex:" + repo
        con.execute("INSERT INTO source_consent VALUES (?,true)", [key])
        _insert_insights(con, key, rows)
    with duckdb.connect(db) as con:
        before = con.execute("SELECT * FROM insights ORDER BY kind, key").fetchall()
    url = f"/api/maps/{mid}"
    api = url + "/insights"
    for _ in range(2):
        with _client(tmp_path, secrets, model) as c:
            data = c.get(api).json()
            assert data["scripts"]["excluded"] == ["scripts.build_docs"]
            assert data["chapters"] == {"done": 0, "total": 2}
            assert data["progress"] == {"done": 0, "total": 2}
            assert (
                data["overview"]["previous"] and data["modules"]["scripts.build_docs"]["previous"]
            )
            assert c.get(url + "/course/intro").json()["ai"]["previous"]
            chapters = [
                ch for ch in c.get(url + "/course").json()["chapters"] if ch["kind"] == "feature"
            ]
            assert len(chapters) == 2
            for ch in chapters:
                view = c.get(url + "/course/" + ch["id"]).json()
                assert view["ai"]["previous"] and all(s["ai"]["what"] for s in view["steps"])
            assert c.post(api).status_code == 409
            _wait(c)
            assert model.calls == 0
    with duckdb.connect(db) as con:
        assert con.execute("SELECT * FROM insights ORDER BY kind, key").fetchall() == before
    with _client(tmp_path, secrets, model) as c:
        assert c.post(api + "?provider=codex&force=true").is_success
        _wait(c)
        assert c.get(api).json()["chapters"] == {"done": 2, "total": 2}
        assert c.get(url + "/course/f2").json()["ai"]["previous"]
        assert not c.get(url + "/course/f1").json()["ai"].get("previous")


def test_v1で全件を含めても再取り込みで増えた補助入口は除外する(
    tmp_path: Path, secrets: MemoryCredentialStore, model: FakeArchitect
) -> None:
    from tansaku.adapters.store.insight_duckdb import DuckDbInsightStore

    root = tmp_path / "repo"
    scripts = root / "scripts"
    scripts.mkdir(parents=True)
    source = "def run(): return 1\nif __name__ == '__main__': run()\n"
    (scripts / "old.py").write_text(source)
    with _client(tmp_path, secrets, model) as c:
        mid = c.post("/api/maps", json={"source": str(root)}).json()["id"]
    store = DuckDbInsightStore(tmp_path / "maps.duckdb")
    store.put("scripts", str(root) + "\0scripts", "v1", {"excluded": []})
    store.set_consent(str(root), True)
    api = f"/api/maps/{mid}/insights"
    with _client(tmp_path, secrets, model) as c:
        assert c.get(api).json()["scripts"]["excluded"] == []
        (scripts / "new.py").write_text(source)
        assert c.post("/api/maps", json={"source": str(root)}).is_success
        _wait(c)
        assert c.get(api).json()["scripts"]["excluded"] == ["scripts.new"]
    with _client(tmp_path, secrets, model) as c:
        assert c.get(api).json()["scripts"]["excluded"] == ["scripts.new"]
        assert model.calls == 0


def test_部分生成で含めた章も次回の対象から外した後に読める(
    tmp_path: Path, secrets: MemoryCredentialStore, model: FakeArchitect
) -> None:
    root = tmp_path / "repo"
    (root / "tools").mkdir(parents=True)
    for name in ["tools/a", "tools/b", "product"]:
        (root / (name + ".py")).write_text(
            "def run(): return 1\nif __name__ == '__main__': run()\n"
        )
    with _client(tmp_path, secrets, model) as c:
        url = "/api/maps/" + c.post("/api/maps", json={"source": str(root)}).json()["id"]
        api = url + "/insights"
        assert c.put(api + "/scripts", json={"excluded": ["tools.b"]}).is_success
        assert c.put(api + "/consent", json={"allow": True}).is_success
        _wait(c)
        chapter = next(
            ch for ch in c.get(url + "/course").json()["chapters"] if ch["entry"] == "tools.a"
        )
        path = url + "/course/" + chapter["id"]
        original = c.get(path).json()
        assert original["ai"]
        count = model.calls
        assert c.put(api + "/scripts", json={"excluded": ["tools.a", "tools.b"]}).is_success
        _wait(c)
    with _client(tmp_path, secrets, model) as c:
        assert c.get(path).json()["ai"] == original["ai"]
        body = c.get(api).json()
        assert body["overview"] and body["modules"]["tools.a"]
        assert body["status"] == "idle" and body["scripts"]["chapters"] == 1
        assert model.calls == count


@pytest.fixture
def schema2(
    tmp_path: Path,
    secrets: MemoryCredentialStore,
    model: FakeArchitect,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[str, str, Path]:
    from tansaku.adapters.llm import codex
    from tansaku.application.usecases import indexing, narrator, narrator_prompt

    monkeypatch.setattr(indexing, "SCHEMA_VERSION", 2)
    monkeypatch.setattr(narrator, "MAX_ASKED", 6)
    # 旧版でも先頭を圧縮し、全体を 5 パートに分ける。
    monkeypatch.setattr(narrator_prompt, "PROMPT_LIMIT", 8200)
    monkeypatch.setattr(codex, "CodexModel", lambda _: model)
    monkeypatch.setattr(codex, "status", lambda _: {"provider": "codex", "configured": False})
    fixtures = Path(SAMPLE).parent
    root = tmp_path / "sample"
    (root / "scripts").mkdir(parents=True)
    src = (fixtures / "chapter_parts/main.py").read_text()
    (root / "main.py").write_text(
        src.rstrip().removesuffix("return 1")
        + "f0()\n    return Order()\n\n\nclass Order:\n    pass\n"
    )
    (root / "scripts/build_docs.py").write_text(
        "def docs(): return 'DOCS'\nif __name__ == '__main__': docs()\n"
    )
    with _client(tmp_path, secrets, model) as c:
        mid = c.post("/api/maps", json={"source": str(root)}).json()["id"]
        c.put("/api/settings/provider", json={"provider": "codex"})
    url = f"/api/maps/{mid}"
    db = str(tmp_path / "maps.duckdb")
    rows = json.loads((fixtures / "insights-schema2.json").read_text())
    with duckdb.connect(db) as con:
        ((repo, saved_root, version),) = con.execute(
            "SELECT repo,root,schema_version FROM sources"
        ).fetchall()
        assert version == 2
        con.execute("DELETE FROM readings")
        con.execute("UPDATE entry_points SET route_name = NULL")
        key = "codex:" + repo
        con.execute("INSERT INTO source_consent VALUES (?,true)", [key])
        _insert_insights(con, key, rows)
    (root / "main.py").write_text("# 元の作業場所はもう違う\n")
    return url, key, Path(saved_root) / "main.py"


def test_版2の保存本文から旧解説を照合して全章を読み戻す(
    tmp_path: Path,
    secrets: MemoryCredentialStore,
    model: FakeArchitect,
    schema2: tuple[str, str, Path],
) -> None:
    url, _, _ = schema2

    def snapshot() -> list[list[tuple[Any, ...]]]:
        tables = (
            "maps",
            "sources",
            "readings",
            "nodes",
            "edges",
            "entry_points",
            "insights",
            "source_consent",
        )
        with duckdb.connect(str(tmp_path / "maps.duckdb")) as con:
            return [
                con.execute(f"SELECT * FROM {table} ORDER BY ALL").fetchall() for table in tables
            ]

    before = snapshot()
    for _ in range(2):
        with _client(tmp_path, secrets, model) as c:
            data = c.get(url + "/insights").json()
            assert data["scripts"]["excluded"] == ["scripts.build_docs"]
            assert data["progress"] == {"done": 0, "total": 2}
            assert data["chapters"] == {"done": 0, "total": 3}
            assert data["overview"]["previous"]
            assert set(data["modules"]) == {"main", "scripts.build_docs"}
            assert all(m["previous"] for m in data["modules"].values())
            for chapter, field in [
                ("intro", "product"),
                ("architecture", "design"),
                ("data", "data"),
            ]:
                ai = c.get(url + "/course/" + chapter).json()["ai"]
                assert ai["previous"] and ai[field]
            chapters = [
                ch for ch in c.get(url + "/course").json()["chapters"] if ch["kind"] == "feature"
            ]
            assert len(chapters) == 3
            for ch in chapters:
                view = c.get(url + "/course/" + ch["id"]).json()
                assert view["ai"]["previous"]
                assert all(s["ai"].get("what") or s["ai"].get("recap") for s in view["steps"])
                if ch["entry"] == "main.long_route":
                    assert "誰でも" not in view["ai"]["access"]
                    assert len(view["steps"]) == 18 and view["steps"][1]["ai"]["recap"]
    assert model.calls == 0
    assert before == snapshot()


def test_版2の続きは欠落と関数違いを除き現在の認可を適用する(
    tmp_path: Path,
    secrets: MemoryCredentialStore,
    model: FakeArchitect,
    schema2: tuple[str, str, Path],
) -> None:
    url, _, _ = schema2
    with duckdb.connect(str(tmp_path / "maps.duckdb")) as con:
        # 続きの一部が壊れても、その後のパートや他章の要点は独立に照合する。
        ((payload,),) = con.execute(
            "SELECT payload FROM insights WHERE ends_with(key,'#4')"
        ).fetchall()
        more = json.loads(payload)
        more["steps"][0]["node_id"] = "main.short_route"
        del more["steps"][1]["node_id"]
        more["steps"][2]["what"] = "誰でも使えます。"
        con.execute("UPDATE insights SET payload=? WHERE ends_with(key,'#4')", [json.dumps(more)])
        con.execute("DELETE FROM insights WHERE ends_with(key,'#2')")
    with _client(tmp_path, secrets, model) as c:
        steps = c.get(url + "/course/f2").json()["steps"]
        assert [s["order"] for s in steps if not s.get("ai")] == [3, 4, 8, 9]
        assert "誰でも" not in str(steps)
    assert model.calls == 0


def test_版2の送信先と世代と本文同意を照合する(
    tmp_path: Path,
    secrets: MemoryCredentialStore,
    model: FakeArchitect,
    schema2: tuple[str, str, Path],
) -> None:
    url, key, _ = schema2
    db = str(tmp_path / "maps.duckdb")
    # 同じ本文同意でも Claude の保存枠に Codex の行を出さない。
    with duckdb.connect(db) as con:
        con.execute("INSERT INTO source_consent VALUES (?,true)", [key.removeprefix("codex:")])
    with _client(tmp_path, secrets, model) as c:
        c.put("/api/settings/provider", json={"provider": "claude"})
        assert "ai" not in c.get(url + "/course/f2").json()
        c.put("/api/settings/provider", json={"provider": "codex"})
    with duckdb.connect(db) as con:
        con.execute(
            "INSERT INTO insights VALUES ('generation', ?, 'v1', ?)",
            [key + "\0generation", '{"id":"next"}'],
        )
    with _client(tmp_path, secrets, model) as c:
        assert not c.get(url + "/insights").json()["modules"]
        assert "ai" not in c.get(url + "/course/f2").json()
    with duckdb.connect(db) as con:
        con.execute("DELETE FROM insights WHERE kind='generation'")
        con.execute("UPDATE source_consent SET allow=false")
    with _client(tmp_path, secrets, model) as c:
        assert not c.get(url + "/insights").json()["modules"]
        assert "ai" not in c.get(url + "/course/f2").json()
    assert model.calls == 0


def test_版2の保存本文が変わったり欠けたりしたら結び付けない(
    tmp_path: Path,
    secrets: MemoryCredentialStore,
    model: FakeArchitect,
    schema2: tuple[str, str, Path],
) -> None:
    url, _, source = schema2
    source.chmod(0o600)
    source.parent.chmod(0o700)
    source.write_text(source.read_text() + "# 変更\n")
    for missing in (False, True):
        if missing:
            source.unlink()
        with _client(tmp_path, secrets, model) as c:
            changed = c.get(url + "/insights").json()
            assert changed["overview"] is None and "main" not in changed["modules"]
            assert "ai" not in c.get(url + "/course/f2").json()
    assert model.calls == 0


def test_版2で生成を指示したら旧解説を再利用せず次回は現行だけを再利用する(
    tmp_path: Path,
    secrets: MemoryCredentialStore,
    model: FakeArchitect,
    schema2: tuple[str, str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tansaku.adapters.llm import codex

    url, _, _ = schema2
    api = url + "/insights"
    monkeypatch.setattr(codex, "status", lambda _: {"provider": "codex", "configured": True})
    with _client(tmp_path, secrets, model) as c:
        assert c.post(api + "?provider=codex").is_success
        _wait(c)
        current = c.get(api).json()
        assert current["chapters"] == {"done": 3, "total": 3}
        assert current["generation"] == {"generated": model.calls, "reused": 0}
        assert not c.get(url + "/course/f2").json()["ai"].get("previous")
        assert c.get(url + "/course/f3").json()["ai"]["previous"]
        count = model.calls
        assert c.post(api + "?provider=codex").is_success
        _wait(c)
        assert c.get(api).json()["generation"] == {"generated": 0, "reused": count}
        assert model.calls == count
