"""まとめた Engine が起き、合い言葉で health に答えるかを確かめる。"""

import json

from desktop_build.check import read_ready


def test_ready_の行から番号と合い言葉を取る() -> None:
    lines = iter(["warning: x\n", json.dumps({"event": "ready", "port": 5, "token": "t"}) + "\n"])
    assert read_ready(lines) == (5, "t")


def test_ready_が無ければ_None() -> None:
    assert read_ready(iter(["boom\n"])) is None
