"""Engine を起こす（ADR 0056）。

1. 127.0.0.1 の空いている番号を取る（port=0）
2. 起動ごとの合い言葉を作り、置き場に engine.json を書く
3. 待ち始めたら、標準出力に 1 行の JSON {"event": "ready", "port", "token"} を出す
4. watch_stdin なら、標準入力が閉じた（Desktop が終わった・落ちた）ところで止まる
5. 止まるとき engine.json を消す
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol, TextIO

import uvicorn

from tansaku.entrypoints.engine.guard import EngineGuard
from tansaku.entrypoints.engine.runfile import EngineAlreadyRunning, RunInfo, claim, release

VERSION = "0.0.1"


class Lines(Protocol):
    """標準入力のかわりに受けるもの：1 行ずつ読め、閉じたら空を返す。"""

    def readline(self) -> str: ...


ALREADY_RUNNING = 3


def exit_now(code: int) -> None:
    """プロセスを今すぐ終える（Issue #240）。

    キーチェーンの許可の窓などで返ってこない作業のスレッドが残っていても、待たない。
    札（engine.json）は run_engine が先に消している。
    """
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


def _say(out: TextIO, **event: object) -> None:
    out.write(json.dumps(event, ensure_ascii=False) + "\n")
    out.flush()


def run_engine(
    data_dir: Path,
    static_dir: Path | None,
    *,
    stdout: TextIO,
    stdin: Lines,
    watch_stdin: bool,
    port: int = 0,
    app_factory: Callable[[Path, Path | None], Any] | None = None,
    grace: float = 5.0,
    hard_exit: Callable[[int], None] = os._exit,
) -> int:
    """grace：止める合図（標準入力が閉じた・SIGTERM）から、終わらない処理を待つ上限の秒数。
    過ぎたら札を消してプロセスを終える（Issue #238）。"""
    from tansaku.entrypoints.server.app import create_app

    factory = app_factory or create_app

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", port))
    bound = int(sock.getsockname()[1])
    token = secrets.token_urlsafe(32)
    pid = os.getpid()
    try:
        claim(data_dir, RunInfo(pid=pid, port=bound, token=token, version=VERSION))
    except EngineAlreadyRunning as exc:
        sock.close()
        _say(stdout, event="already_running", port=exc.info.port, pid=exc.info.pid)
        return ALREADY_RUNNING
    try:
        app = EngineGuard(factory(data_dir, static_dir), token=token, port=bound)
        config = uvicorn.Config(
            app,
            log_level="warning",
            lifespan="on",
            timeout_graceful_shutdown=max(1, int(grace)),
        )
        server = uvicorn.Server(config)
        stopped = threading.Event()

        if watch_stdin:

            def _watch() -> None:
                try:
                    while stdin.readline():
                        pass
                except (OSError, ValueError):
                    pass  # 読めなくなったのも、閉じたのと同じ
                server.should_exit = True

            threading.Thread(target=_watch, name="engine-stdin", daemon=True).start()

        def _ready() -> None:
            while not server.started and not server.should_exit:
                threading.Event().wait(0.02)
            if server.started:
                _say(stdout, event="ready", port=bound, token=token, version=VERSION)

        def _watchdog() -> None:
            # 止める合図のあと grace 秒で終わらなければ、札を消してプロセスを終える
            while not server.should_exit:
                if stopped.wait(0.1):
                    return
            if not stopped.wait(grace + 1):
                release(data_dir, pid)
                hard_exit(0)

        threading.Thread(target=_ready, name="engine-ready", daemon=True).start()
        threading.Thread(target=_watchdog, name="engine-watchdog", daemon=True).start()
        try:
            server.run(sockets=[sock])
        finally:
            stopped.set()
        return 0
    finally:
        sock.close()
        release(data_dir, pid)
