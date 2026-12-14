"""LaunchAgent の中身（plist）を作る。秘密の値は入れない（LLM の認証はキーチェーン。ADR 0034）。"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SERVER_LABEL = "dev.tansaku.server"
UPDATE_LABEL = "dev.tansaku.update"
PORT = 8780  # 開発の `tansaku serve`（8765）とぶつけない
UPDATE_INTERVAL = 300  # 秒。main が進んだかを確かめる間
SYSTEM_PATH = ["/usr/bin", "/bin", "/usr/sbin", "/sbin"]


@dataclass(frozen=True)
class Layout:
    """常駐に使う場所と道具。"""

    app_dir: Path  # 動かす専用のクローン（開発用とは別）
    log_dir: Path
    agents_dir: Path  # ~/Library/LaunchAgents
    state_file: Path  # 最後に動かした main の sha
    uv: str
    path: str
    uid: int
    port: int = PORT
    data_dir: Path | None = None  # Tansaku のデータの置き場（ADR 0043）。None は Tansaku の既定

    @classmethod
    def default(
        cls, home: Path, *, uv: str, path: str, uid: int, data_dir: Path | None = None
    ) -> Layout:
        data = home / ".local" / "share" / "tansaku"
        return cls(
            app_dir=data / "app",
            log_dir=home / "Library" / "Logs" / "Tansaku",
            agents_dir=home / "Library" / "LaunchAgents",
            state_file=data / "deployed-sha",
            uv=uv,
            path=path,
            uid=uid,
            data_dir=data_dir,
        )

    @property
    def busy_file(self) -> Path:
        """解説づくりで更新を待ち始めた時刻（ADR 0052）。"""
        return self.state_file.with_name("update-waiting-since")

    def plist_path(self, label: str) -> Path:
        return self.agents_dir / f"{label}.plist"

    def target(self, label: str) -> str:
        return f"gui/{self.uid}/{label}"


def path_env(tools: Iterable[str]) -> str:
    """launchd の PATH：道具（uv・git・npm・node）のフォルダを先に、重なりを除く。"""
    dirs: list[str] = []
    for d in [str(Path(t).parent) for t in tools] + SYSTEM_PATH:
        if d not in dirs:
            dirs.append(d)
    return ":".join(dirs)


def _server_env(layout: Layout) -> dict[str, str]:
    env = {"PATH": layout.path}
    if layout.data_dir is not None:
        env["TANSAKU_DATA_DIR"] = str(layout.data_dir)
    return env


def server_plist(layout: Layout) -> dict[str, Any]:
    """サーバー（API と画面）：ログインで起動し、落ちたら起き直す。127.0.0.1 だけで待つ。"""
    return {
        "Label": SERVER_LABEL,
        "ProgramArguments": [
            layout.uv,
            "run",
            "--no-dev",
            "--project",
            str(layout.app_dir),
            "tansaku",
            "serve",
            "--port",
            str(layout.port),
        ],
        "WorkingDirectory": str(layout.app_dir),
        "EnvironmentVariables": _server_env(layout),
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 10,
        "StandardOutPath": str(layout.log_dir / "server.log"),
        "StandardErrorPath": str(layout.log_dir / "server.log"),
    }


def update_plist(layout: Layout) -> dict[str, Any]:
    """更新：数分おきに main を確かめ、進んでいれば取り込んで起き直させる。"""
    log = str(layout.log_dir / "update.log")
    return {
        "Label": UPDATE_LABEL,
        "ProgramArguments": [
            layout.uv,
            "run",
            "--no-dev",
            "--project",
            str(layout.app_dir / "tools" / "macos_service"),
            "tansaku-service",
            "update",
        ],
        "WorkingDirectory": str(layout.app_dir),
        "EnvironmentVariables": {"PATH": layout.path},
        "RunAtLoad": True,
        "StartInterval": UPDATE_INTERVAL,
        "StandardOutPath": log,
        "StandardErrorPath": log,
    }
