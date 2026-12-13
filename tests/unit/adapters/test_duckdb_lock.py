"""地図のファイルに別のプロセスが鍵をかけているとき（Issue #90）。待ってやり直し、だめなら StoreBusy。"""

import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from tansaku.adapters.store.duckdb_store import DuckDbGraphStore
from tansaku.application.ports import StoreBusy

HOLD = """
import sys, time, duckdb
con = duckdb.connect(sys.argv[1])
print("locked", flush=True)
time.sleep(float(sys.argv[2]))
con.close()
"""


def _hold(path: Path, seconds: float) -> subprocess.Popen[str]:
    p = subprocess.Popen(
        [sys.executable, "-c", HOLD, str(path), str(seconds)], stdout=subprocess.PIPE, text=True
    )
    assert p.stdout is not None
    assert p.stdout.readline().strip() == "locked"
    return p


@pytest.fixture
def path(tmp_path: Path) -> Iterator[Path]:
    yield tmp_path / "maps.duckdb"


def test_鍵が外れるまで待って開ける(path: Path) -> None:
    p = _hold(path, 1.0)
    t = time.monotonic()
    store = DuckDbGraphStore(path, wait_seconds=10)
    store.close()
    p.wait()
    assert time.monotonic() - t >= 0.5


def test_待っても開けなければ_StoreBusy(path: Path) -> None:
    p = _hold(path, 5.0)
    try:
        with pytest.raises(StoreBusy) as e:
            DuckDbGraphStore(path, wait_seconds=0.3)
        assert "ほかの Tansaku" in str(e.value)
    finally:
        p.kill()
        p.wait()
