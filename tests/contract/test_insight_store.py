"""解説の置き場の口の約束（ADR 0044）。メモリと DuckDB が同じ答えを返す。"""

from collections.abc import Callable
from pathlib import Path

import pytest

from tansaku.adapters.store.insight_duckdb import DuckDbInsightStore
from tansaku.adapters.store.memory import MemoryInsightStore
from tansaku.application.ports import InsightStore

pytestmark = pytest.mark.contract

Factory = Callable[[Path], InsightStore]


@pytest.fixture(params=["memory", "duckdb"])
def make(request: pytest.FixtureRequest) -> Factory:
    if request.param == "memory":
        mem = MemoryInsightStore()
        return lambda _p: mem
    return lambda p: DuckDbInsightStore(p / "maps.duckdb")


def test_残したものを鍵で読み戻す(make: Factory, tmp_path: Path) -> None:
    s = make(tmp_path)
    assert s.get("module", "a.b", "d1") is None
    s.put("module", "a.b", "d1", {"role": "役目", "n": [1, 2]})
    assert make(tmp_path).get("module", "a.b", "d1") == {"role": "役目", "n": [1, 2]}
    assert s.get("module", "a.b", "d2") is None
    assert s.get("overview", "a.b", "d1") is None


def test_同じ鍵は置き換える(make: Factory, tmp_path: Path) -> None:
    s = make(tmp_path)
    s.put("module", "a", "d", {"v": 1})
    s.put("module", "a", "d", {"v": 2})
    assert s.get("module", "a", "d") == {"v": 2}


def test_リポジトリごとの許可(make: Factory, tmp_path: Path) -> None:
    s = make(tmp_path)
    assert s.consent("/r") is None
    s.set_consent("/r", True)
    assert make(tmp_path).consent("/r") is True
    s.set_consent("/r", False)
    assert s.consent("/r") is False
    assert s.consent("/other") is None
