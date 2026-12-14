"""tansaku engine：空いている番号で起き、ready を知らせ、標準入力が閉じたら止まる（ADR 0056）。"""

import io
import json
import os
import threading
import urllib.error
import urllib.request
from pathlib import Path

from tansaku.entrypoints.engine.run import run_engine


class _Pipe:
    """閉じるまで readline が待つ標準入力のかわり。"""

    def __init__(self) -> None:
        self._closed = threading.Event()

    def readline(self) -> str:
        self._closed.wait()
        return ""

    def close_pipe(self) -> None:
        self._closed.set()


def _get(url: str, token: str | None) -> int:
    req = urllib.request.Request(url)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return int(r.status)
    except urllib.error.HTTPError as e:
        return e.code


def test_起きて_ready_を出し_標準入力が閉じたら止まる(tmp_path: Path) -> None:
    out = io.StringIO()
    ready = threading.Event()

    class _Out(io.StringIO):
        def write(self, s: str) -> int:
            n = out.write(s)
            if "\n" in s:
                ready.set()
            return n

    stdin = _Pipe()
    done: list[int] = []
    t = threading.Thread(
        target=lambda: done.append(
            run_engine(tmp_path, None, stdout=_Out(), stdin=stdin, watch_stdin=True)
        ),
        daemon=True,
    )
    t.start()
    assert ready.wait(20)
    line = json.loads(out.getvalue().splitlines()[0])
    assert line["event"] == "ready"
    port, token = line["port"], line["token"]
    assert port > 0 and len(token) >= 32

    info = json.loads((tmp_path / "engine.json").read_text())
    assert info["port"] == port and info["pid"] == os.getpid()

    base = f"http://127.0.0.1:{port}"
    assert _get(f"{base}/api/health", None) == 401
    assert _get(f"{base}/api/health", token) == 200

    stdin.close_pipe()
    t.join(20)
    assert not t.is_alive()
    assert done == [0]
    assert not (tmp_path / "engine.json").exists()


def test_同じ置き場で2つ目は起きない(tmp_path: Path) -> None:
    (tmp_path / "engine.json").write_text(
        json.dumps({"pid": os.getppid(), "port": 1, "token": "x", "version": "0"})
    )
    out = io.StringIO()
    code = run_engine(tmp_path, None, stdout=out, stdin=_Pipe(), watch_stdin=False)
    assert code == 3
    assert json.loads(out.getvalue())["event"] == "already_running"


def test_終わらない処理が残っていても_決まった時間で止まり札を消す(tmp_path: Path) -> None:
    """Issue #238：止める合図のあと、終わらない処理を待ち続けない。"""
    from fastapi import FastAPI

    stuck = threading.Event()

    def factory(data_dir: Path, static_dir: Path | None) -> FastAPI:
        app = FastAPI()

        @app.get("/api/stuck")
        def _stuck() -> dict[str, str]:
            stuck.set()
            threading.Event().wait(60)  # 終わらない処理のかわり
            return {}

        return app

    out = io.StringIO()
    stdin = _Pipe()
    exits: list[int] = []
    done: list[int] = []
    t = threading.Thread(
        target=lambda: done.append(
            run_engine(
                tmp_path,
                None,
                stdout=out,
                stdin=stdin,
                watch_stdin=True,
                app_factory=factory,
                grace=1.0,
                hard_exit=exits.append,
            )
        ),
        daemon=True,
    )
    t.start()
    for _ in range(200):
        if out.getvalue():
            break
        threading.Event().wait(0.05)
    line = json.loads(out.getvalue().splitlines()[0])
    threading.Thread(
        target=lambda: _get(f"http://127.0.0.1:{line['port']}/api/stuck", line["token"]),
        daemon=True,
    ).start()
    assert stuck.wait(10)
    stdin.close_pipe()
    for _ in range(100):
        if exits or done:
            break
        threading.Event().wait(0.1)
    assert exits == [0] or done == [0]
    assert not (tmp_path / "engine.json").exists()
