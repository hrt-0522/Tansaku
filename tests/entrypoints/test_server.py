"""サーバーの API：入口（Web・CLI・MCP）が同じ操作を HTTP で呼ぶ（ADR 0015）。"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tansaku.adapters.secrets.memory import MemoryCredentialStore
from tansaku.application.ports import LlmFailed, StoreBusy, ToolSpec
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

    async def ask(
        self, *, system: str, prompt: str, tools: list[ToolSpec], env: dict[str, str]
    ) -> str:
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
    assert client.get("/api/health").json() == {"status": "ok"}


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
    assert c.get("/api/health").json() == {"status": "ok"}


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

    monkeypatch.setattr(server, "index", busy)
    res = client.post("/api/maps", json={"path": SAMPLE})
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "cache_busy"


def test_ロードマップは_all_で全部(client: TestClient, map_id: str) -> None:
    body = client.get(f"/api/maps/{map_id}/roadmap", params={"all": "true"}).json()
    assert all(step["omitted"] == 0 for step in body["steps"])
