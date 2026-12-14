"""Engine の守り（ADR 0056）：Host の検査と、起動ごとの合い言葉。

- Host が 127.0.0.1:<番号> か localhost:<番号> でなければ 421（DNS の付け替えで入られないため）
- /session?token=… は合い言葉をクッキーにして / へ送る（Desktop の窓が最初に開く）
- /api は合い言葉（Authorization: Bearer か、クッキー）が無ければ 401
- 画面のファイルは合い言葉なしで出す（秘密は無い）
"""

from __future__ import annotations

import hmac
from http.cookies import SimpleCookie
from urllib.parse import parse_qs

from starlette.responses import JSONResponse, RedirectResponse
from starlette.types import ASGIApp, Receive, Scope, Send

COOKIE = "tansaku_session"


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


class EngineGuard:
    def __init__(self, app: ASGIApp, *, token: str, port: int) -> None:
        self.app = app
        self.token = token
        self.hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    def _same(self, given: str | None) -> bool:
        return given is not None and hmac.compare_digest(given.encode(), self.token.encode())

    def _presented(self, headers: dict[str, str]) -> str | None:
        auth = headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        jar: SimpleCookie = SimpleCookie()
        jar.load(headers.get("cookie", ""))
        morsel = jar.get(COOKIE)
        return morsel.value if morsel is not None else None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
        if headers.get("host", "") not in self.hosts:
            await _error(421, "wrong_host", "この宛先では受けません")(scope, receive, send)
            return
        path: str = scope["path"]
        if path == "/session":
            query = parse_qs(scope.get("query_string", b"").decode("latin-1"))
            if not self._same((query.get("token") or [None])[0]):
                await _error(401, "unauthorized", "合い言葉が違います")(scope, receive, send)
                return
            res = RedirectResponse("/", status_code=303)
            res.set_cookie(COOKIE, self.token, httponly=True, samesite="strict", path="/")
            await res(scope, receive, send)
            return
        if path.startswith("/api") and not self._same(self._presented(headers)):
            await _error(401, "unauthorized", "合い言葉が要ります")(scope, receive, send)
            return
        await self.app(scope, receive, send)
