"""地図ごとの学んだ記録の口の約束（Issue #112）。メモリも DuckDB も同じ答えを返し、DuckDB は開き直しても残る。"""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from tansaku.adapters.store.duckdb_store import DuckDbGraphStore
from tansaku.adapters.store.memory import MemoryGraphStore
from tansaku.application.ports import ProgressStore

pytestmark = pytest.mark.contract


@pytest.fixture(params=["memory", "duckdb"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[ProgressStore]:
    makers: dict[str, Callable[[], ProgressStore]] = {
        "memory": MemoryGraphStore,
        "duckdb": lambda: DuckDbGraphStore(tmp_path / "maps.duckdb"),
    }
    s = makers[request.param]()
    yield s
    s.close()


def test_残した値をそのまま読める(store: ProgressStore) -> None:
    value = {"step": 2, "answers": {"q1": "main.py の create_order"}, "path": ["a", "b"]}
    store.put_progress("m1", "guide", value, "2026-12-14T03:00:00+09:00")
    store.put_progress("m1", "roadmap.read", ["s1", "s2"], "2026-12-14T03:01:00+09:00")
    got = store.progress("m1")
    assert got == {
        "guide": (value, "2026-12-14T03:00:00+09:00"),
        "roadmap.read": (["s1", "s2"], "2026-12-14T03:01:00+09:00"),
    }


def test_地図ごとに分かれ_同じ鍵は置き換わる(store: ProgressStore) -> None:
    store.put_progress("m1", "guide", {"step": 1}, "t1")
    store.put_progress("m2", "guide", {"step": 9}, "t1")
    store.put_progress("m1", "guide", {"step": 3}, "t2")
    assert store.progress("m1") == {"guide": ({"step": 3}, "t2")}
    assert store.progress("m2") == {"guide": ({"step": 9}, "t1")}


def test_消せる_無いものを消しても落ちない(store: ProgressStore) -> None:
    store.put_progress("m1", "guide", 1, "t")
    store.delete_progress("m1", "guide")
    store.delete_progress("m1", "nope")
    assert store.progress("m1") == {}


def test_DuckDB_は開き直しても残る(tmp_path: Path) -> None:
    s = DuckDbGraphStore(tmp_path / "maps.duckdb")
    s.put_progress("m1", "guide", {"日本語": "答え"}, "t")
    s.close()
    again = DuckDbGraphStore(tmp_path / "maps.duckdb")
    try:
        assert again.progress("m1") == {"guide": ({"日本語": "答え"}, "t")}
    finally:
        again.close()
