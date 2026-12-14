"""動かす専用のクローンを、main に合わせて作り直す（取り込み・ビルド・起き直し）。"""

from __future__ import annotations

import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from tansaku_service.agents import SERVER_LABEL, Layout


class Failed(Exception):
    """手順のどれかが落ちた。"""


Runner = Callable[..., str]


def run(args: list[str], cwd: Path | None = None) -> str:
    """コマンドを動かし、標準出力を返す。落ちたら Failed。"""
    done = subprocess.run(args, check=False, cwd=cwd, capture_output=True, text=True)
    if done.returncode != 0:
        raise Failed(f"{' '.join(args)}（{done.returncode}）\n{done.stderr.strip()}")
    return done.stdout


def needs_deploy(deployed: str | None, remote: str) -> bool:
    return deployed != remote


def deployed_sha(layout: Layout) -> str | None:
    f = layout.state_file
    return f.read_text().strip() or None if f.exists() else None


def build(layout: Layout, runner: Runner) -> None:
    """Python の依存と画面（clients/web）を作る。"""
    app = layout.app_dir
    runner([layout.uv, "sync", "--locked", "--no-dev", "--project", str(app)], cwd=app)
    web = app / "clients" / "web"
    runner(["npm", "ci", "--no-audit", "--no-fund"], cwd=web)
    runner(["npm", "run", "build"], cwd=web)


def prepare(layout: Layout, runner: Runner, *, force: bool = False) -> str | None:
    """main が進んでいれば（force なら必ず）取り込んで作る。作った sha を返す。"""
    app = layout.app_dir
    runner(["git", "-C", str(app), "fetch", "--quiet", "origin", "main"])
    remote = runner(["git", "-C", str(app), "rev-parse", "origin/main"]).strip()
    if not force and not needs_deploy(deployed_sha(layout), remote):
        return None
    runner(["git", "-C", str(app), "reset", "--quiet", "--hard", remote])
    build(layout, runner)
    return remote


def remember(layout: Layout, sha: str) -> None:
    layout.state_file.parent.mkdir(parents=True, exist_ok=True)
    layout.state_file.write_text(sha + "\n")


MAX_WAIT = 60 * 60  # 解説づくりを待つのは、最初に待ってからこの秒数まで


def _waited_since(layout: Layout) -> float | None:
    f = layout.busy_file
    try:
        return float(f.read_text().strip())
    except (OSError, ValueError):
        return None


def update(
    layout: Layout,
    runner: Runner = run,
    *,
    busy: Callable[[], bool] = lambda: False,
    now: Callable[[], float] = time.time,
) -> bool:
    """main が進んでいれば取り込み、作り、サーバーを起き直させる。したら True。

    サーバーが解説を作っているあいだ（busy）は、取り込みもせず次の回に回す。
    ただし最初に待ってから MAX_WAIT を過ぎたら、走っていても更新する。
    ビルドが落ちたら、動いているサーバーはそのままにし、覚えた sha も変えない（次の回にやり直す）。
    """
    if busy():
        since = _waited_since(layout)
        if since is None:
            layout.busy_file.parent.mkdir(parents=True, exist_ok=True)
            layout.busy_file.write_text(f"{now()}\n")
            return False
        if now() - since < MAX_WAIT:
            return False
    layout.busy_file.unlink(missing_ok=True)
    sha = prepare(layout, runner)
    if sha is None:
        return False
    runner(["launchctl", "kickstart", "-k", layout.target(SERVER_LABEL)])
    remember(layout, sha)
    return True
