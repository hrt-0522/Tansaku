"""サーバーの API：入口（Web・CLI・MCP）が同じ操作を HTTP で呼ぶ（ADR 0015）。"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tansaku.adapters.secrets.memory import MemoryCredentialStore
from tansaku.application.ports import FetchFailed, LlmFailed, StoreBusy, ToolSpec
from tansaku.application.usecases.credentials import CredentialStoreUnavailable
from tansaku.entrypoints.server.app import create_app

SAMPLE = str(Path(__file__).parents[1] / "fixtures" / "sample_repo")
M = "sample_app"


@pytest.fixture
def secrets() -> MemoryCredentialStore:
    return MemoryCredentialStore()


class FakeChat:
    def __init__(self) -> None:
        self.fail = False
        self.tool_names: set[str] = set()

    async def ask(
        self, *, system: str, prompt: str, tools: list[ToolSpec], env: dict[str, str]
    ) -> str:
        self.tool_names = {t.name for t in tools}
        if self.fail:
            raise LlmFailed("LLM が答えを返せませんでした（error_max_turns）")
        tools[0].run({"query": "create_order"})
        return "sample_app/main.py:17 で受けます"


@pytest.fixture
def fake_chat() -> FakeChat:
    return FakeChat()


@pytest.fixture
def client(tmp_path: Path, secrets: MemoryCredentialStore, fake_chat: FakeChat) -> TestClient:
    return TestClient(create_app(cache_dir=tmp_path, credentials=secrets, chat_model=fake_chat))


@pytest.fixture
def map_id(client: TestClient) -> str:
    res = client.post("/api/maps", json={"path": SAMPLE})
    assert res.status_code == 200
    return str(res.json()["id"])


def test_health(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok", "busy": False}


def test_地図を作ると_id_と数が返る(client: TestClient) -> None:
    body = client.post("/api/maps", json={"path": SAMPLE}).json()
    assert body["id"]
    assert body["summary"]["entry_points"] == 4
    assert body["root"].endswith("sample_repo")


def test_同じフォルダは同じ_id(client: TestClient, map_id: str) -> None:
    again = client.post("/api/maps", json={"path": SAMPLE}).json()
    assert again["id"] == map_id


def test_無いフォルダは_400(client: TestClient, tmp_path: Path) -> None:
    res = client.post("/api/maps", json={"path": str(tmp_path / "nope")})
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "path_not_found"


def test_地図の数(client: TestClient, map_id: str) -> None:
    body = client.get(f"/api/maps/{map_id}").json()
    assert body["summary"]["unreached_functions"] == 3


def test_無い地図は_404(client: TestClient) -> None:
    res = client.get("/api/maps/nope/entries")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "map_not_found"


def test_入口は上限で切る(client: TestClient, map_id: str) -> None:
    body = client.get(f"/api/maps/{map_id}/entries", params={"limit": 2}).json()
    assert body["total"] == 4
    assert len(body["items"]) == 2


def test_流れ(client: TestClient, map_id: str) -> None:
    body = client.get(f"/api/maps/{map_id}/flow", params={"entry": f"{M}.main.create_order"}).json()
    assert any(r["dst"] == f"{M}.db.get_db" for r in body["rows"])


def test_無い入口の流れは_404(client: TestClient, map_id: str) -> None:
    res = client.get(f"/api/maps/{map_id}/flow", params={"entry": "nope"})
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "entry_not_found"


def test_届かない関数(client: TestClient, map_id: str) -> None:
    assert client.get(f"/api/maps/{map_id}/unreachable").json()["total"] == 3


def test_ロードマップ(client: TestClient, map_id: str) -> None:
    body = client.get(f"/api/maps/{map_id}/roadmap").json()
    assert body["steps"]


def test_教科書の章の一覧と章(client: TestClient, map_id: str) -> None:
    body = client.get(f"/api/maps/{map_id}/course").json()
    assert body["explained"] == body["reachable"]
    first = next(c for c in body["chapters"] if c["kind"] == "feature")
    chapter = client.get(f"/api/maps/{map_id}/course/{first['id']}").json()
    assert chapter["entry"] == first["entry"]
    assert chapter["steps"][0]["node_id"] == first["entry"]
    assert "blocks" in chapter["steps"][0] and "exits" in chapter["steps"][0]
    # 章の終わりの確認の問題（Issue #224）。答えの番号も返し、画面が選ぶまで隠す
    assert isinstance(chapter["checks"], list)
    for c in (x for ch in body["chapters"] if ch["kind"] == "feature" for x in [ch]):
        got = client.get(f"/api/maps/{map_id}/course/{c['id']}").json()["checks"]
        for q in got:
            assert {"id", "kind", "prompt", "choices", "answer", "multi", "step", "explain"} <= set(
                q
            )


def test_教科書の無い章は_404(client: TestClient, map_id: str) -> None:
    res = client.get(f"/api/maps/{map_id}/course/nope")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "chapter_not_found"


def test_流れの段_1(client: TestClient, map_id: str) -> None:
    body = client.get(
        f"/api/maps/{map_id}/flow", params={"entry": f"{M}.main.create_order", "zoom": 1}
    ).json()
    assert body["zoom"] == 1


def test_流れの段_3_はまだ_400(client: TestClient, map_id: str) -> None:
    res = client.get(
        f"/api/maps/{map_id}/flow", params={"entry": f"{M}.main.create_order", "zoom": 3}
    )
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "zoom_not_ready"


def test_入出力と依存(client: TestClient, map_id: str) -> None:
    res = client.get(f"/api/maps/{map_id}/io", params={"entry": f"{M}.main.create_order"})
    assert res.status_code == 200
    assert res.json()["receives"][0]["id"] == f"{M}.db.get_db"
    assert res.json()["outputs"] == []


def test_無い入口の入出力は_404(client: TestClient, map_id: str) -> None:
    res = client.get(f"/api/maps/{map_id}/io", params={"entry": "nope"})
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "entry_not_found"


def test_機能一覧(client: TestClient, map_id: str) -> None:
    body = client.get(f"/api/maps/{map_id}/features").json()
    assert body["total"] == len(body["items"])
    assert sum(len(f["entries"]) for f in body["items"]) == 4
    assert {"id", "name", "module", "framework", "entries", "reach", "named_by"} <= set(
        body["items"][0]
    )


def test_層(client: TestClient, map_id: str) -> None:
    body = client.get(f"/api/maps/{map_id}/layers").json()
    assert body["layers"][0]["id"] == "api"
    assert "violations" in body


def test_画面のファイルを配る(tmp_path: Path) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<!doctype html><title>t</title>", encoding="utf-8")
    c = TestClient(create_app(cache_dir=tmp_path, static_dir=web))
    assert "<title>t</title>" in c.get("/").text
    assert c.get("/api/health").json() == {"status": "ok", "busy": False}


KEY = "sk-ant-" + "api03-" + "k" * 40 + "ABCD"


def test_LLM_の認証は_入れる前は無い(client: TestClient) -> None:
    assert client.get("/api/settings/llm").json() == {
        "configured": False,
        "kind": None,
        "last4": None,
    }


def test_LLM_の認証を入れると_末尾_4_文字だけ返す(
    client: TestClient, secrets: MemoryCredentialStore
) -> None:
    res = client.put("/api/settings/llm", json={"kind": "api_key", "value": KEY})
    assert res.status_code == 200
    assert res.json() == {"configured": True, "kind": "api_key", "last4": "ABCD"}
    assert KEY not in res.text
    assert KEY not in client.get("/api/settings/llm").text
    assert secrets.values() != []


def test_LLM_の認証を消す(client: TestClient) -> None:
    client.put("/api/settings/llm", json={"kind": "api_key", "value": KEY})
    assert client.delete("/api/settings/llm").json()["configured"] is False


def test_おかしな認証は_400_で値を返さない(client: TestClient) -> None:
    res = client.put("/api/settings/llm", json={"kind": "setup_token", "value": KEY})
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "invalid_credential"
    assert KEY not in res.text


def test_形の崩れた頼みでも_値を返さない(client: TestClient) -> None:
    res = client.put("/api/settings/llm", json={"value": KEY})  # kind が無い
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "invalid_request"
    assert KEY not in res.text


class _Broken(MemoryCredentialStore):
    def get(self, name: str) -> str | None:
        raise CredentialStoreUnavailable("キーチェーンが無い")


def test_キーチェーンが使えなければ_503(tmp_path: Path) -> None:
    c = TestClient(create_app(cache_dir=tmp_path, credentials=_Broken()))
    res = c.get("/api/settings/llm")
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "keyring_unavailable"


def test_チャットは_認証が無ければ_409(client: TestClient, map_id: str) -> None:
    res = client.post(f"/api/maps/{map_id}/chat", json={"question": "何をする？"})
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "no_credential"


def test_チャットは_地図の問い合わせから答え_AI_の印を付ける(
    client: TestClient, map_id: str
) -> None:
    client.put("/api/settings/llm", json={"kind": "api_key", "value": KEY})
    res = client.post(
        f"/api/maps/{map_id}/chat",
        json={
            "question": "注文は？",
            "context": {"view": "flow", "entry": f"{M}.main.create_order", "zoom": 2},
            "history": [{"role": "user", "text": "前"}],
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["origin"] == "llm"
    assert body["queries"][0]["tool"] == "find_nodes"
    assert f"{M}.main.create_order" in body["nodes"]
    assert body["cited"] == [{"file": "sample_app/main.py", "line": 17, "known": True}]
    assert KEY not in res.text


def test_チャットは_送信許可があれば本文を読む道具も渡す(
    client: TestClient, map_id: str, fake_chat: FakeChat
) -> None:
    # 認証より先に許可を決める（許可と認証がそろうと、裏で解説を作り始めるため）
    assert (
        client.put(f"/api/maps/{map_id}/insights/consent", json={"allow": True}).status_code == 200
    )
    client.put("/api/settings/llm", json={"kind": "api_key", "value": KEY})
    res = client.post(f"/api/maps/{map_id}/chat", json={"question": "q"})
    assert res.status_code == 200
    assert res.json()["source_sent"] is True
    assert "read_source" in fake_chat.tool_names


def test_チャットは_送信許可が無ければ本文を読まない(
    client: TestClient, map_id: str, fake_chat: FakeChat
) -> None:
    client.put("/api/settings/llm", json={"kind": "api_key", "value": KEY})
    res = client.post(f"/api/maps/{map_id}/chat", json={"question": "q"})
    assert res.json()["source_sent"] is False
    assert "read_source" not in fake_chat.tool_names


def test_LLM_が答えられなければ_502(client: TestClient, map_id: str, fake_chat: FakeChat) -> None:
    client.put("/api/settings/llm", json={"kind": "api_key", "value": KEY})
    fake_chat.fail = True
    res = client.post(f"/api/maps/{map_id}/chat", json={"question": "q"})
    assert res.status_code == 502
    assert res.json()["error"]["code"] == "llm_failed"


def test_空の質問は_400(client: TestClient, map_id: str) -> None:
    client.put("/api/settings/llm", json={"kind": "api_key", "value": KEY})
    res = client.post(f"/api/maps/{map_id}/chat", json={"question": "  "})
    assert res.status_code == 400


def test_地図のファイルが使われていれば_503(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import tansaku.entrypoints.server.app as server

    def busy(*_a: object, **_k: object) -> None:
        raise StoreBusy("ほかの Tansaku が地図のファイルを使っています")

    monkeypatch.setattr(server, "index_and_remember", busy)
    res = client.post("/api/maps", json={"path": SAMPLE})
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "cache_busy"


def test_ロードマップは_all_で全部(client: TestClient, map_id: str) -> None:
    body = client.get(f"/api/maps/{map_id}/roadmap", params={"all": "true"}).json()
    assert all(step["omitted"] == 0 for step in body["steps"])


# --- 取り込み元（ADR 0041）---


def test_source_で手元のフォルダを渡すとコピーを読む(client: TestClient, tmp_path: Path) -> None:
    body = client.post("/api/maps", json={"source": SAMPLE}).json()
    assert body["summary"]["entry_points"] == 4
    assert body["name"] == "sample_repo"
    assert body["root"].startswith(str(tmp_path))  # ワークスペース（コピー）
    assert body["origin"]["kind"] == "local"
    assert body["origin"]["source"] == str(Path(SAMPLE).resolve())
    assert set(body["origin"]["excluded"]) >= {"secret", "too_large", "binary", "symlink"}


def test_source_が先で_path_は後(client: TestClient, tmp_path: Path) -> None:
    body = client.post("/api/maps", json={"source": SAMPLE, "path": str(tmp_path / "x")}).json()
    assert body["origin"]["source"] == str(Path(SAMPLE).resolve())


def test_path_だけでも今まで通り(client: TestClient, map_id: str) -> None:
    again = client.post("/api/maps", json={"source": SAMPLE}).json()
    assert again["id"] == map_id


def test_受けない_URL_は_400(client: TestClient) -> None:
    for bad in ["file:///etc", "http://github.com/a/b", "https://u:p@example.com/a/b"]:
        res = client.post("/api/maps", json={"source": bad})
        assert res.status_code == 400, bad
        assert res.json()["error"]["code"] == "invalid_source"
        assert "p@" not in res.json()["error"]["message"]


def test_source_も_path_も無ければ_400(client: TestClient) -> None:
    res = client.post("/api/maps", json={})
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "invalid_source"


class FakeRemote:
    """Git の取り込みの偽物：見本のリポジトリをコピーして返す。"""

    def __init__(self, base: Path) -> None:
        self.base = base
        self.seen: list[object] = []
        self.fail: Exception | None = None

    def prepare(self, spec: object):  # type: ignore[no-untyped-def]
        import shutil

        from tansaku.application.ports import Origin, Workspace
        from tansaku.domain.intake import REASONS, GitSpec

        assert isinstance(spec, GitSpec)
        self.seen.append(spec)
        if self.fail:
            raise self.fail
        root = self.base / spec.name
        if not root.exists():
            shutil.copytree(SAMPLE, root)
        return Workspace(
            root=root,
            repo="git:" + spec.key,
            origin=Origin("git", spec.url, spec.ref, "a" * 40, dict.fromkeys(REASONS, 0), {}),
        )


@pytest.fixture
def remote(tmp_path: Path) -> FakeRemote:
    return FakeRemote(tmp_path / "remote")


@pytest.fixture
def git_client(
    tmp_path: Path, secrets: MemoryCredentialStore, fake_chat: FakeChat, remote: FakeRemote
) -> TestClient:
    return TestClient(
        create_app(cache_dir=tmp_path, credentials=secrets, chat_model=fake_chat, remote=remote)
    )


def test_Git_の_URL_から地図を作る(git_client: TestClient, remote: FakeRemote) -> None:
    res = git_client.post(
        "/api/maps", json={"source": "https://github.com/acme/shop.git", "ref": "v1"}
    )
    assert res.status_code == 200
    body = res.json()
    assert body["name"] == "shop"
    assert body["origin"] == {
        "kind": "git",
        "source": "https://github.com/acme/shop.git",
        "ref": "v1",
        "commit": "a" * 40,
        "excluded": body["origin"]["excluded"],
        "samples": {},
    }
    assert body["summary"]["entry_points"] == 4
    same = git_client.post(
        "/api/maps", json={"source": "https://github.com/acme/shop", "ref": "v1"}
    )
    assert same.json()["id"] == body["id"]
    other = git_client.post("/api/maps", json={"source": "https://github.com/acme/shop"})
    assert other.json()["id"] != body["id"]


@pytest.mark.parametrize(
    ("exc", "status", "code"),
    [
        ("auth", 401, "git_auth_failed"),
        ("fetch", 502, "fetch_failed"),
        ("large", 413, "repo_too_large"),
        ("nogit", 503, "git_unavailable"),
    ],
)
def test_取り込みの誤り(
    git_client: TestClient, remote: FakeRemote, exc: str, status: int, code: str
) -> None:
    from tansaku.application.ports import FetchFailed, GitAuthFailed, GitUnavailable, RepoTooLarge

    remote.fail = {
        "auth": GitAuthFailed("鍵が要ります"),
        "fetch": FetchFailed("つながらない"),
        "large": RepoTooLarge("大きすぎる"),
        "nogit": GitUnavailable("git が無い"),
    }[exc]
    res = git_client.post("/api/maps", json={"source": "https://github.com/acme/shop"})
    assert res.status_code == status
    assert res.json()["error"]["code"] == code


TOKEN = "ghp_" + "x" * 36


def test_Git_の鍵を入れて末尾_4_文字だけ返す(
    client: TestClient, secrets: MemoryCredentialStore
) -> None:
    assert client.get("/api/settings/git").json() == {"items": []}
    res = client.put("/api/settings/git", json={"host": "GitHub.com", "value": TOKEN})
    assert res.status_code == 200
    assert res.json() == {"items": [{"host": "github.com", "last4": "xxxx"}]}
    assert TOKEN not in res.text
    assert TOKEN in secrets.values()
    assert client.delete("/api/settings/git/github.com").json() == {"items": []}
    assert TOKEN not in secrets.values()


def test_Git_の鍵のおかしな入力は_400(client: TestClient) -> None:
    for body in [{"host": "-evil", "value": TOKEN}, {"host": "github.com", "value": "a b c"}]:
        res = client.put("/api/settings/git", json=body)
        assert res.status_code == 400
        assert res.json()["error"]["code"] == "invalid_credential"
        assert TOKEN not in res.text


def test_Git_の鍵は取り込みに渡る(
    tmp_path: Path, secrets: MemoryCredentialStore, fake_chat: FakeChat
) -> None:
    import tansaku.entrypoints.server.app as server

    seen: dict[str, object] = {}

    def fake_open(spec: object, work_dir: Path, token_for, remote=None):  # type: ignore[no-untyped-def]
        seen["token"] = token_for("github.com")
        raise FetchFailed("止める")

    c = TestClient(create_app(cache_dir=tmp_path, credentials=secrets, chat_model=fake_chat))
    c.put("/api/settings/git", json={"host": "github.com", "value": TOKEN})
    mp = pytest.MonkeyPatch()
    mp.setattr(server, "open_source", fake_open)
    try:
        c.post("/api/maps", json={"source": "https://github.com/acme/private"})
    finally:
        mp.undo()
    assert seen["token"] == TOKEN


def test_フォルダの木とモジュールの札(client: TestClient, map_id: str) -> None:
    tree = client.get(f"/api/maps/{map_id}/tree").json()
    assert any(f["path"] == "sample_app/" for f in tree["items"])
    card = client.get(f"/api/maps/{map_id}/module", params={"id": f"{M}.services.orders"})
    assert card.status_code == 200
    assert card.json()["file"] == "sample_app/services/orders.py"
    res = client.get(f"/api/maps/{map_id}/module", params={"id": "nope"})
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "module_not_found"


def test_ソースは地図のファイルの行だけを返す(client: TestClient, map_id: str) -> None:
    res = client.get(
        f"/api/maps/{map_id}/source", params={"file": "sample_app/main.py", "start": 1, "end": 2}
    )
    assert res.status_code == 200
    assert res.json()["lines"][0].startswith("from fastapi")
    bad = client.get(f"/api/maps/{map_id}/source", params={"file": "../../pyproject.toml"})
    assert bad.status_code == 404
    assert bad.json()["error"]["code"] == "file_not_in_map"


def test_推測した構造を依存と比べる(client: TestClient, map_id: str) -> None:
    body = {
        "groups": [
            {"name": "全体", "places": ["sample_app/"]},
            {"name": "処理", "places": ["sample_app/services/"]},
        ],
        "arrows": [{"src": "全体", "dst": "処理"}],
    }
    res = client.post(f"/api/maps/{map_id}/reflexion", json=body)
    assert res.status_code == 200
    assert res.json()["matches"][0]["src"] == "全体"
    bad = client.post(
        f"/api/maps/{map_id}/reflexion",
        json={"groups": body["groups"], "arrows": [{"src": "全体", "dst": "無い"}]},
    )
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "invalid_groups"


def test_エディターの見方の問い合わせ(client: TestClient, map_id: str) -> None:
    base = f"/api/maps/{map_id}"
    files = client.get(f"{base}/files").json()["items"]
    assert any(f["path"] == "sample_app/main.py" for f in files)
    o = client.get(f"{base}/outline", params={"file": "sample_app/main.py"}).json()
    assert o["module"] == f"{M}.main"
    assert client.get(f"{base}/outline", params={"file": "x.py"}).status_code == 404
    links = client.get(f"{base}/links", params={"node": f"{M}.main.create_order"}).json()
    assert links["node"]["name"] == "create_order"
    assert client.get(f"{base}/links", params={"node": "nope"}).status_code == 404
    un = client.get(f"{base}/unresolved").json()
    assert un["total"] == 2
    g = client.get(f"{base}/layer-graph").json()
    assert g["edges"]


# --- 永続化（ADR 0043）---


def test_サーバーを作り直しても一覧と地図が残る(
    tmp_path: Path, secrets: MemoryCredentialStore, fake_chat: FakeChat
) -> None:
    first = TestClient(create_app(cache_dir=tmp_path, credentials=secrets, chat_model=fake_chat))
    made = first.post("/api/maps", json={"source": SAMPLE}).json()
    again = TestClient(create_app(cache_dir=tmp_path, credentials=secrets, chat_model=fake_chat))
    listed = again.get("/api/maps").json()
    assert listed["total"] == 1
    item = listed["items"][0]
    assert item["id"] == made["id"]
    assert item["origin"] == made["origin"]
    assert item["summary"] == made["summary"]
    assert item["updated_at"]
    entries = again.get(f"/api/maps/{made['id']}/entries").json()
    assert entries["total"] == 4


def test_置き場を持たないサーバーは残さない(
    secrets: MemoryCredentialStore, fake_chat: FakeChat
) -> None:
    c = TestClient(create_app(cache_dir=None, credentials=secrets, chat_model=fake_chat))
    c.post("/api/maps", json={"source": SAMPLE})
    again = TestClient(create_app(cache_dir=None, credentials=secrets, chat_model=fake_chat))
    assert again.get("/api/maps").json()["total"] == 0


# --- 学んだ記録（Issue #112）---


def test_学んだ記録を残して読み戻す(client: TestClient, map_id: str) -> None:
    assert client.get(f"/api/maps/{map_id}/progress").json() == {"items": {}, "updated_at": {}}
    value = {"step": 2, "answers": {"q1": "答え"}}
    res = client.put(f"/api/maps/{map_id}/progress/guide", json={"value": value})
    assert res.status_code == 200
    body = client.get(f"/api/maps/{map_id}/progress").json()
    assert body["items"] == {"guide": value}
    assert body["updated_at"]["guide"]
    assert client.delete(f"/api/maps/{map_id}/progress/guide").status_code == 200
    assert client.get(f"/api/maps/{map_id}/progress").json()["items"] == {}


def test_学んだ記録はサーバーを作り直しても残る(
    tmp_path: Path, secrets: MemoryCredentialStore, fake_chat: FakeChat
) -> None:
    first = TestClient(create_app(cache_dir=tmp_path, credentials=secrets, chat_model=fake_chat))
    mid = first.post("/api/maps", json={"source": SAMPLE}).json()["id"]
    first.put(f"/api/maps/{mid}/progress/roadmap.read", json={"value": ["s1"]})
    again = TestClient(create_app(cache_dir=tmp_path, credentials=secrets, chat_model=fake_chat))
    assert again.get(f"/api/maps/{mid}/progress").json()["items"] == {"roadmap.read": ["s1"]}


def test_学んだ記録のおかしな入力は断る(client: TestClient, map_id: str) -> None:
    bad_key = client.put(f"/api/maps/{map_id}/progress/Bad%20Key", json={"value": 1})
    assert bad_key.status_code == 400
    assert bad_key.json()["error"]["code"] == "invalid_request"
    big = client.put(f"/api/maps/{map_id}/progress/guide", json={"value": "x" * 300_000})
    assert big.status_code == 413
    assert big.json()["error"]["code"] == "progress_too_large"
    none = client.put("/api/maps/nope/progress/guide", json={"value": 1})
    assert none.status_code == 404


def test_置き場を持たないサーバーでも記録はメモリに持つ(
    secrets: MemoryCredentialStore, fake_chat: FakeChat
) -> None:
    c = TestClient(create_app(cache_dir=None, credentials=secrets, chat_model=fake_chat))
    mid = c.post("/api/maps", json={"source": SAMPLE}).json()["id"]
    c.put(f"/api/maps/{mid}/progress/guide", json={"value": {"step": 1}})
    assert c.get(f"/api/maps/{mid}/progress").json()["items"] == {"guide": {"step": 1}}


def test_手元のフォルダの中のフォルダだけを返す(client: TestClient, tmp_path: Path) -> None:
    # Issue #123：トップページのフォルダブラウザ
    root = tmp_path / "pick"
    (root / "app" / ".git").mkdir(parents=True)
    (root / "lib").mkdir()
    (root / "lib" / "pyproject.toml").write_text("")
    (root / "notes").mkdir()
    (root / ".hidden").mkdir()
    (root / "README.md").write_text("x")
    res = client.get("/api/fs/dirs", params={"path": str(root)})
    assert res.status_code == 200
    body = res.json()
    assert body["path"] == str(root)
    assert body["parent"] == str(tmp_path)
    assert [(i["name"], i["repo"]) for i in body["items"]] == [
        ("app", True),
        ("lib", True),
        ("notes", False),
    ]
    assert body["items"][0]["path"] == str(root / "app")


def test_フォルダの指定が無ければホームを返し_無い場所や_ファイルは断る(
    client: TestClient, tmp_path: Path
) -> None:
    assert client.get("/api/fs/dirs").json()["path"] == str(Path.home())
    missing = client.get("/api/fs/dirs", params={"path": str(tmp_path / "nope")})
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "dir_not_found"
    f = tmp_path / "a.txt"
    f.write_text("x")
    bad = client.get("/api/fs/dirs", params={"path": str(f)})
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "not_a_directory"


class FakeChooser:
    def __init__(self, answer: str | None = None, available: bool = True) -> None:
        self.answer = answer
        self.available = available
        self.started: list[str | None] = []

    def __call__(self, start: str | None) -> str | None:
        from tansaku.entrypoints.server.folders import PickerUnavailable

        if not self.available:
            raise PickerUnavailable("この機械ではフォルダの選択の窓を出せません")
        self.started.append(start)
        return self.answer


def test_フォルダの選択の窓で選んだ場所を返す(
    tmp_path: Path, secrets: MemoryCredentialStore, fake_chat: FakeChat
) -> None:
    # Issue #125：Mac では Finder の選択の窓を出す
    pick = FakeChooser(answer="/Users/u/src/app")
    c = TestClient(
        create_app(
            cache_dir=tmp_path, credentials=secrets, chat_model=fake_chat, folder_chooser=pick
        )
    )
    res = c.post("/api/fs/choose", json={"start": "~/src"})
    assert res.status_code == 200
    assert res.json() == {"path": "/Users/u/src/app"}
    assert pick.started == ["~/src"]
    pick.answer = None
    assert c.post("/api/fs/choose", json={}).json() == {"path": None}


def test_窓を出せない機械では_picker_unavailable(
    tmp_path: Path, secrets: MemoryCredentialStore, fake_chat: FakeChat
) -> None:
    c = TestClient(
        create_app(
            cache_dir=tmp_path,
            credentials=secrets,
            chat_model=fake_chat,
            folder_chooser=FakeChooser(available=False),
        )
    )
    res = c.post("/api/fs/choose", json={})
    assert res.status_code == 501
    assert res.json()["error"]["code"] == "picker_unavailable"


def test_関数とクラスの中身を返す(client: TestClient, map_id: str) -> None:
    base = f"/api/maps/{map_id}"
    cls = client.get(f"{base}/inside", params={"node": f"{M}.services.orders.OrderService"})
    assert cls.status_code == 200
    assert cls.json()["methods"][0]["name"] == "__init__"
    fn = client.get(f"{base}/inside", params={"node": f"{M}.services.orders.OrderService.place"})
    assert [p["name"] for p in fn.json()["params"]] == ["self", "payload"]
    bad = client.get(f"{base}/inside", params={"node": "nope"})
    assert bad.status_code == 404
    assert bad.json()["error"]["code"] == "node_not_found"


# --- 読み込んだリポジトリを消す（Issue #190）---


def test_消すと_一覧から消え_読んだ記録と_Tansaku_のコピーも消える(
    client: TestClient, map_id: str, tmp_path: Path
) -> None:
    root = Path(client.get(f"/api/maps/{map_id}").json()["root"])
    assert root.is_dir() and tmp_path in root.parents  # 置き場の中のコピー
    client.put(f"/api/maps/{map_id}/progress/guide", json={"value": {"step": 1}})
    res = client.delete(f"/api/maps/{map_id}")
    assert res.status_code == 200
    assert res.json() == {"deleted": map_id}
    assert client.get("/api/maps").json()["total"] == 0
    assert client.get(f"/api/maps/{map_id}").status_code == 404
    assert not root.exists()
    assert Path(SAMPLE).is_dir()  # 元のフォルダには触らない
    # 同じフォルダを読み直すと、記録は空から始まる
    again = client.post("/api/maps", json={"path": SAMPLE}).json()["id"]
    assert client.get(f"/api/maps/{again}/progress").json()["items"] == {}


def test_消したあと_サーバーを作り直しても戻らない(
    tmp_path: Path, secrets: MemoryCredentialStore, fake_chat: FakeChat
) -> None:
    first = TestClient(create_app(cache_dir=tmp_path, credentials=secrets, chat_model=fake_chat))
    mid = first.post("/api/maps", json={"source": SAMPLE}).json()["id"]
    first.delete(f"/api/maps/{mid}")
    again = TestClient(create_app(cache_dir=tmp_path, credentials=secrets, chat_model=fake_chat))
    assert again.get("/api/maps").json()["total"] == 0
    assert again.get(f"/api/maps/{mid}").status_code == 404


def test_ほかのリポジトリは残る(client: TestClient, map_id: str, tmp_path: Path) -> None:
    other = tmp_path / "other"
    (other / "pkg").mkdir(parents=True)
    (other / "pkg" / "__init__.py").write_text("def f():\n    return 1\n")
    oid = client.post("/api/maps", json={"path": str(other)}).json()["id"]
    client.delete(f"/api/maps/{map_id}")
    items = client.get("/api/maps").json()["items"]
    assert [i["id"] for i in items] == [oid]
    assert client.get(f"/api/maps/{oid}/entries").status_code == 200
    assert other.is_dir()


def test_無いリポジトリを消すと_404(client: TestClient) -> None:
    res = client.delete("/api/maps/nope")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "map_not_found"


def test_解説を作っている途中は_消さずに_409(client: TestClient, map_id: str) -> None:
    import threading

    stop = threading.Event()
    t = threading.Thread(target=stop.wait)
    t.start()
    jobs = client.app.state.insight_jobs  # type: ignore[attr-defined]
    jobs.threads[map_id] = t
    try:
        res = client.delete(f"/api/maps/{map_id}")
        assert res.status_code == 409
        assert res.json()["error"]["code"] == "insights_running"
        assert client.get(f"/api/maps/{map_id}").status_code == 200
    finally:
        stop.set()
        t.join()


def test_置き場を持たないサーバーでも消せる(
    secrets: MemoryCredentialStore, fake_chat: FakeChat
) -> None:
    c = TestClient(create_app(cache_dir=None, credentials=secrets, chat_model=fake_chat))
    mid = c.post("/api/maps", json={"source": SAMPLE}).json()["id"]
    assert c.delete(f"/api/maps/{mid}").status_code == 200
    assert c.get("/api/maps").json()["total"] == 0
    assert Path(SAMPLE).is_dir()


def test_ioで同じ関数の各モデルにルートが付く(client: TestClient, tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "api.py").write_text("""from fastapi import FastAPI
app = FastAPI()
@app.get("/items", response_model=list[Item])
@app.post("/items", response_model=None)
def items(): pass
""")
    mid = client.post("/api/maps", json={"path": str(repo)}).json()["id"]
    res = client.get(f"/api/maps/{mid}/io", params={"entry": "api.items"})
    assert res.json()["outputs"] == [
        {
            "kind": "response_model",
            "raw": "list[Item]",
            "line": 3,
            "methods": ["GET"],
            "path": "/items",
        },
        {"kind": "response_model", "raw": "None", "line": 4, "methods": ["POST"], "path": "/items"},
    ]


def test_変更の影響を既存の地図からたどる(client: TestClient, map_id: str) -> None:
    url = f"/api/maps/{map_id}/impact"
    response = client.get(url, params={"node": f"{M}.services.orders.OrderService.place"})
    assert response.status_code == 200
    assert any(e["path"] == "/orders" for e in response.json()["entries"])
    assert client.get(url, params={"node": "missing"}).status_code == 404
