"""tansaku-service：常駐を入れる・外す・様子を見る・更新する（docs/operations/runbook.md）。

uv run --project tools/macos_service tansaku-service install    # 入れる（何度でもやり直せる）
uv run --project tools/macos_service tansaku-service status     # 様子を見る
uv run --project tools/macos_service tansaku-service uninstall  # 外す
tansaku-service update  # 更新の LaunchAgent が数分おきに呼ぶ
"""

from __future__ import annotations

import argparse
import json
import os
import plistlib
import shutil
import sys
import time
import urllib.request
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from tansaku_service.agents import (
    SERVER_LABEL,
    UPDATE_LABEL,
    Layout,
    path_env,
    server_plist,
    update_plist,
)
from tansaku_service.deploy import Failed, Runner, deployed_sha, prepare, remember, run, update

LABELS = (SERVER_LABEL, UPDATE_LABEL)


def healthy(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as r:
            return bool(r.status == 200)
    except OSError:
        return False


def server_busy(port: int, opener: Callable[..., Any] = urllib.request.urlopen) -> bool:
    """サーバーが解説を作っているか。答えない・前の版で分からないときは False。"""
    try:
        with opener(f"http://127.0.0.1:{port}/api/health", timeout=2) as r:
            return bool(json.loads(r.read()).get("busy", False))
    except (OSError, ValueError, AttributeError):
        return False


def wait_healthy(port: int, seconds: float = 60) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if healthy(port):
            return True
        time.sleep(1)
    return False


def _unload(layout: Layout, runner: Runner) -> None:
    for label in LABELS:
        try:
            runner(["launchctl", "bootout", layout.target(label)])
        except Failed:
            pass  # 読み込まれていなければそれでよい


BOOTSTRAP_PAUSES = (0.5, 1.0, 2.0, 4.0)
"""bootstrap をやり直す前の間（秒）。bootout のすぐあとは、launchd が外し終えるまで
「5: Input/output error」で落ちることがある（Issue #109）。"""


def _bootstrap(layout: Layout, label: str, runner: Runner, sleep: Callable[[float], None]) -> None:
    args = ["launchctl", "bootstrap", f"gui/{layout.uid}", str(layout.plist_path(label))]
    for pause in BOOTSTRAP_PAUSES:
        try:
            runner(args)
            return
        except Failed:
            sleep(pause)
    runner(args)  # 最後の 1 回。落ちたら Failed のまま上げる


def install(
    layout: Layout,
    source: str,
    runner: Runner = run,
    wait: Callable[[int], bool] = wait_healthy,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    """動かす専用のクローンを作り（あれば使い回す）、作って、LaunchAgent を入れて読み込む。"""
    layout.log_dir.mkdir(parents=True, exist_ok=True)
    layout.agents_dir.mkdir(parents=True, exist_ok=True)
    if not (layout.app_dir / ".git").is_dir():
        layout.app_dir.parent.mkdir(parents=True, exist_ok=True)
        runner(["git", "clone", "--quiet", "--branch", "main", source, str(layout.app_dir)])
    sha = prepare(layout, runner, force=True)
    assert sha is not None
    _unload(layout, runner)
    for label, plist in (
        (SERVER_LABEL, server_plist(layout)),
        (UPDATE_LABEL, update_plist(layout)),
    ):
        layout.plist_path(label).write_bytes(plistlib.dumps(plist))
    remember(layout, sha)
    for label in LABELS:
        _bootstrap(layout, label, runner, sleep)
    return wait(layout.port)


def uninstall(layout: Layout, runner: Runner = run) -> None:
    """LaunchAgent を止めて外す。クローンとログは残す（消すのは手順書のとおり手で）。"""
    _unload(layout, runner)
    for label in LABELS:
        layout.plist_path(label).unlink(missing_ok=True)


def status(layout: Layout, runner: Runner = run) -> int:
    ok = True
    for label in LABELS:
        try:
            out = runner(["launchctl", "print", layout.target(label)])
            state = next(
                (ln.strip() for ln in out.splitlines() if ln.strip().startswith("state =")), "?"
            )
            pid = next(
                (ln.strip() for ln in out.splitlines() if ln.strip().startswith("pid =")), ""
            )
            print(f"{label}: {state} {pid}".rstrip())
        except Failed:
            print(f"{label}: 読み込まれていない")
            ok = False
    up = healthy(layout.port)
    print(f"http://127.0.0.1:{layout.port}/ : {'動いている' if up else '答えない'}")
    print(f"動かしている main：{deployed_sha(layout) or '?'}")
    print(f"ログ：{layout.log_dir}")
    return 0 if ok and up else 1


def current_layout() -> Layout:
    """データの置き場は、install を動かした開発用のクローンの data/（ADR 0043）。

    plist は install のときだけ書くので、update（動かす専用のクローンから動く）では使わない。
    """
    uv = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")
    tools = [uv] + [t for t in (shutil.which(n) for n in ("git", "npm", "node")) if t]
    data = Path(__file__).resolve().parents[4] / "data"
    return Layout.default(Path.home(), uv=uv, path=path_env(tools), uid=os.getuid(), data_dir=data)


def _origin() -> str:
    repo = Path(__file__).resolve().parents[4]
    return run(["git", "-C", str(repo), "remote", "get-url", "origin"]).strip()


def main(argv: list[str] | None = None) -> int:
    if sys.platform != "darwin":
        print("macOS だけで動く", file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(prog="tansaku-service", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("install", help="入れる（何度でもやり直せる）")
    p.add_argument("--source", default=None, help="クローンのもと（既定：このリポジトリの origin）")
    sub.add_parser("uninstall", help="外す")
    sub.add_parser("status", help="様子を見る")
    sub.add_parser("update", help="main が進んでいれば取り込んで起き直させる")
    args = parser.parse_args(argv)
    layout = current_layout()
    try:
        if args.command == "install":
            up = install(layout, args.source or _origin())
            print(f"http://127.0.0.1:{layout.port}/ で" + ("動いている" if up else "まだ答えない"))
            return 0 if up else 1
        if args.command == "uninstall":
            uninstall(layout)
            print("外した（クローンとログは残した）")
            return 0
        if args.command == "status":
            return status(layout)
        stamp = datetime.now().isoformat(timespec="seconds")
        if update(layout, busy=lambda: server_busy(layout.port)):
            print(f"{stamp} 取り込んで起き直させた：{deployed_sha(layout)}", flush=True)
        elif layout.busy_file.exists():
            print(f"{stamp} 解説を作っているので、更新を次の回に回した", flush=True)
        return 0
    except Failed as exc:
        print(f"落ちた：{exc}", file=sys.stderr)
        return 1
