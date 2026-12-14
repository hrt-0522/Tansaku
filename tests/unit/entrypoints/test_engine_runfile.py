"""engine.json：動いている Engine の見つけ方（ADR 0056）。"""

import json
import os
import stat
from pathlib import Path

import pytest

from tansaku.entrypoints.engine.runfile import (
    EngineAlreadyRunning,
    RunInfo,
    claim,
    read_runfile,
    release,
)


def _info(pid: int = 0) -> RunInfo:
    return RunInfo(pid=pid or os.getpid(), port=5555, token="tok", version="0.0.1")


def test_書いた_engine_json_を読み戻せる(tmp_path: Path) -> None:
    info = _info()
    claim(tmp_path, info, alive=lambda pid: False)
    assert read_runfile(tmp_path) == info
    raw = json.loads((tmp_path / "engine.json").read_text())
    assert raw["port"] == 5555 and "started_at" in raw


def test_本人だけが読める(tmp_path: Path) -> None:
    claim(tmp_path, _info(), alive=lambda pid: False)
    mode = stat.S_IMODE((tmp_path / "engine.json").stat().st_mode)
    assert mode == 0o600


def test_無ければ_None(tmp_path: Path) -> None:
    assert read_runfile(tmp_path) is None


def test_壊れていれば_None(tmp_path: Path) -> None:
    (tmp_path / "engine.json").write_text("{")
    assert read_runfile(tmp_path) is None


def test_動いている_Engine_があれば2つ目は起きない(tmp_path: Path) -> None:
    claim(tmp_path, _info(pid=111), alive=lambda pid: False)
    with pytest.raises(EngineAlreadyRunning) as e:
        claim(tmp_path, _info(pid=222), alive=lambda pid: pid == 111)
    assert e.value.info.pid == 111


def test_止まった_Engine_の残りは上書きする(tmp_path: Path) -> None:
    claim(tmp_path, _info(pid=111), alive=lambda pid: False)
    claim(tmp_path, _info(pid=222), alive=lambda pid: False)
    found = read_runfile(tmp_path)
    assert found is not None and found.pid == 222


def test_自分のものだけを消す(tmp_path: Path) -> None:
    claim(tmp_path, _info(pid=111), alive=lambda pid: False)
    release(tmp_path, pid=222)
    assert read_runfile(tmp_path) is not None
    release(tmp_path, pid=111)
    assert not (tmp_path / "engine.json").exists()
