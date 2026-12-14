"""engine.json（ADR 0056）：置き場で動いている Engine を、Desktop・CLI・MCP が見つけるための札。

同じ置き場で Engine は 1 つだけ（DuckDB を 2 つのプロセスで書けないため）。
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

NAME = "engine.json"


@dataclass(frozen=True)
class RunInfo:
    pid: int
    port: int
    token: str
    version: str


class EngineAlreadyRunning(Exception):
    def __init__(self, info: RunInfo) -> None:
        super().__init__(f"この置き場では、もう動いています（pid {info.pid}・番号 {info.port}）")
        self.info = info


def pid_alive(pid: int) -> bool:
    """そのプロセスが動いているか（シグナル 0 を送って確かめる）。"""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def read_runfile(data_dir: Path) -> RunInfo | None:
    try:
        raw = json.loads((data_dir / NAME).read_text())
        return RunInfo(
            pid=int(raw["pid"]),
            port=int(raw["port"]),
            token=str(raw["token"]),
            version=str(raw["version"]),
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None


def claim(data_dir: Path, info: RunInfo, alive: Callable[[int], bool] = pid_alive) -> None:
    """札を書く。動いている Engine の札があれば EngineAlreadyRunning。止まったものの札は上書き。"""
    found = read_runfile(data_dir)
    if found is not None and found.pid != info.pid and alive(found.pid):
        raise EngineAlreadyRunning(found)
    data_dir.mkdir(parents=True, exist_ok=True)
    body = {**asdict(info), "started_at": datetime.now(UTC).isoformat(timespec="seconds")}
    tmp = data_dir / f".{NAME}.{info.pid}"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(body, f, ensure_ascii=False)
    os.chmod(tmp, 0o600)
    os.replace(tmp, data_dir / NAME)


def release(data_dir: Path, pid: int) -> None:
    """自分の札だけを消す（ほかの Engine の札は残す）。"""
    found = read_runfile(data_dir)
    if found is not None and found.pid == pid:
        (data_dir / NAME).unlink(missing_ok=True)
