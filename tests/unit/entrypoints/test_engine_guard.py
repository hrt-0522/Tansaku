"""Engine の守り：Host の検査と合い言葉（ADR 0056）。"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from tansaku.entrypoints.engine.guard import COOKIE, EngineGuard

TOKEN = "t0ken"
PORT = 51234


def _client(base: str = f"http://127.0.0.1:{PORT}") -> TestClient:
    app = FastAPI()

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/")
    def index() -> dict[str, str]:
        return {"page": "web"}

    return TestClient(EngineGuard(app, token=TOKEN, port=PORT), base_url=base)


def test_合い言葉が無い_api_は_401() -> None:
    r = _client().get("/api/health")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthorized"


def test_Bearer_の合い言葉で通る() -> None:
    r = _client().get("/api/health", headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 200


def test_違う合い言葉は_401() -> None:
    r = _client().get("/api/health", headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401


def test_session_でクッキーを受け取り_画面へ送る() -> None:
    c = _client()
    r = c.get(f"/session?token={TOKEN}", follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "/"
    cookie = r.headers["set-cookie"]
    assert f"{COOKIE}={TOKEN}" in cookie
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie
    assert c.get("/api/health").status_code == 200


def test_session_の合い言葉が違えば_401() -> None:
    r = _client().get("/session?token=nope", follow_redirects=False)
    assert r.status_code == 401


def test_画面のファイルは合い言葉なしで出す() -> None:
    assert _client().get("/").json() == {"page": "web"}


def test_localhost_も受ける() -> None:
    r = _client(f"http://localhost:{PORT}").get(
        "/api/health", headers={"Authorization": f"Bearer {TOKEN}"}
    )
    assert r.status_code == 200


def test_ほかの_Host_は_421() -> None:
    r = _client("http://evil.example").get(
        "/api/health", headers={"Authorization": f"Bearer {TOKEN}"}
    )
    assert r.status_code == 421


def test_番号の違う_Host_も_421() -> None:
    assert _client("http://127.0.0.1:1").get("/").status_code == 421
