"""手元のフォルダを選ぶ窓（Issue #125、ADR 0047）。

ブラウザだけでは、フォルダの場所（絶対パス）を返す選択の窓を出せない。サーバーは利用者の Mac の上で
動くので、macOS の `choose folder`（osascript）で Finder の選択の窓を出し、選んだ場所を返す。
Mac でないとき・窓を出せないときは PickerUnavailable を投げ、画面は自分の中のフォルダブラウザを使う。
"""

from __future__ import annotations

import os
import platform
import subprocess
from collections.abc import Callable

PROMPT = "Tansaku で読むフォルダを選んでください"
CANCELED = "(-128)"
WAIT_SECONDS = 600

Runner = Callable[[list[str]], "subprocess.CompletedProcess[str]"]


class PickerUnavailable(Exception):
    """この機械では、フォルダの選択の窓を出せない。"""


def _run(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, timeout=WAIT_SECONDS, check=False)


def _quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _script(start: str | None) -> list[str]:
    choose = f"set p to choose folder with prompt {_quote(PROMPT)}"
    if start:
        choose += f" default location (POSIX file {_quote(os.path.expanduser(start))})"
    # activate で osascript を前に出し、窓がブラウザの後ろに隠れないようにする
    return ["osascript", "-e", "activate", "-e", choose, "-e", "POSIX path of p"]


def mac_choose_folder(
    start: str | None, *, run: Runner = _run, system: str | None = None
) -> str | None:
    """Finder の選択の窓を出し、選んだフォルダを返す。やめたら None。"""
    if (system or platform.system()) != "Darwin":
        raise PickerUnavailable("この機械（Mac 以外）では、フォルダの選択の窓を出せません")
    tries = [start, None] if start else [None]
    for s in tries:
        try:
            done = run(_script(s))
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise PickerUnavailable("フォルダの選択の窓を出せませんでした") from exc
        if done.returncode == 0:
            path = done.stdout.strip()
            return path.rstrip("/") or "/"
        if CANCELED in done.stderr:
            return None
        # 始める場所が無いなどで失敗したときは、始める場所なしでもう一度出す
    raise PickerUnavailable("フォルダの選択の窓を出せませんでした（画面の中で選んでください）")
