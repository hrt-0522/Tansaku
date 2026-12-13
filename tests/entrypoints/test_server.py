"""サーバーの API：入口（Web・CLI・MCP）が同じ操作を HTTP で呼ぶ（ADR 0015）。"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tansaku.entrypoints.server.app import create_app

SAMPLE = str(Path(__file__).parents[1] / "fixtures" / "sample_repo")
M = "sample_app"


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(cache_dir=tmp_path))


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
