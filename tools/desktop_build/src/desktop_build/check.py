"""まとめた Engine が起き、合い言葉で /api/health に答えるかを確かめる。"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path

from desktop_build.plan import Step


def read_ready(lines: Iterator[str]) -> tuple[int, str] | None:
    for line in lines:
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if isinstance(ev, dict) and ev.get("event") == "ready":
            return int(ev["port"]), str(ev["token"])
    return None


def _status(url: str, token: str | None) -> int:
    req = urllib.request.Request(url)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return int(r.status)
    except urllib.error.HTTPError as e:
        return e.code


def _codex_ready(base: str, token: str) -> bool:
    # 空のデータ領域。実行権限・同梱 SDK・App Server の初期化と未認証応答まで。
    req = urllib.request.Request(
        base + "/api/settings/provider",
        data=b'{"provider":"codex"}',
        method="PUT",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as response:
        result = json.load(response)
    return (
        result["provider"] == "codex"
        and result.get("model") == "gpt-6.2-sol"
        and result["configured"] is False
        and result.get("can_login") is True
    )


def run_check(step: Step, timeout: float = 120) -> list[str]:
    """問題があれば、その説明を返す（空なら通った）。"""
    with tempfile.TemporaryDirectory(prefix="tansaku-check-") as data:
        proc = subprocess.Popen(
            [*step.argv, "--data-dir", data],
            env={"HOME": data, "PATH": data},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        assert proc.stdout is not None and proc.stdin is not None
        got: list[tuple[int, str] | None] = []
        reader = threading.Thread(target=lambda: got.append(read_ready(iter(proc.stdout))))
        reader.daemon = True
        reader.start()
        reader.join(timeout)
        problems: list[str] = []
        ready = got[0] if got else None
        if ready is None:
            problems.append(f"{timeout:.0f} 秒待っても ready が出なかった")
        else:
            port, token = ready
            base = f"http://127.0.0.1:{port}"
            if _status(f"{base}/api/health", None) != 401:
                problems.append("合い言葉なしの /api/health が 401 にならない")
            if _status(f"{base}/api/health", token) != 200:
                problems.append("合い言葉付きの /api/health が 200 にならない")
            if _status(f"{base}/index.html", None) != 200:
                problems.append("画面（/index.html）を配っていない")
            internal = Path(step.argv[0]).parent / "_internal"
            if not (internal / "licenses/codex/Apache-2.0.txt").is_file():
                problems.append("Codex のライセンスが無い")
            if not os.access(internal / "codex_cli_bin/bin/codex", os.X_OK):
                problems.append("同梱の Codex に実行権限が無い")
            try:
                if not _codex_ready(base, token):
                    problems.append("同梱 SDK が Codex の未認証状態を確認できない")
            except (OSError, ValueError, KeyError):
                problems.append("Codex の確認に失敗")
        proc.stdin.close()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
            problems.append("標準入力を閉じても止まらなかった")
        return problems
