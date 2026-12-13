"""開いた地図の一覧の口の約束（ADR 0043）。メモリも DuckDB も同じ答えを返し、DuckDB は開き直しても残る。"""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from tansaku.adapters.store.duckdb_store import DuckDbGraphStore
from tansaku.adapters.store.memory import MemoryGraphStore
from tansaku.application.ports import Origin, SourceRecord, SourceRegistry
from tansaku.domain.map import MapKey

pytestmark = pytest.mark.contract


def record(i: str, at: str, ref: str | None = None) -> SourceRecord:
    return SourceRecord(
        id=i,
        root=f"/data/workspaces/{i}/demo",
        origin=Origin(
            kind="git",
            source="https://github.com/a/demo",
            ref=ref,
            commit="c" * 40,
            excluded={"secret": 1, "binary": 0},
            samples={"secret": [".env"]},
        ),
        key=MapKey(
            repo="git:github.com/a/demo", commit="f" * 64, schema_version=2, adapters=("b", "a")
        ),
        summary={"files": 3, "nodes": {"function": 5}},
        updated_at=at,
    )


@pytest.fixture(params=["memory", "duckdb"])
def registry(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[SourceRegistry]:
    makers: dict[str, Callable[[], SourceRegistry]] = {
        "memory": MemoryGraphStore,
        "duckdb": lambda: DuckDbGraphStore(tmp_path / "maps.duckdb"),
    }
    s = makers[request.param]()
    yield s
    s.close()


def test_残した記録をそのまま読める(registry: SourceRegistry) -> None:
    r = record("x1", "2026-12-14T03:00:00+09:00", ref="v1")
    registry.remember(r)
    assert registry.record("x1") == r
    assert registry.records() == [r]


def test_無い記録は_None(registry: SourceRegistry) -> None:
    assert registry.record("nope") is None
    assert registry.records() == []


def test_同じ_id_は置き換わり_新しい順に並ぶ(registry: SourceRegistry) -> None:
    registry.remember(record("a", "2026-12-14T01:00:00+09:00"))
    registry.remember(record("b", "2026-12-14T02:00:00+09:00"))
    registry.remember(record("a", "2026-12-14T03:00:00+09:00", ref="main"))
    got = registry.records()
    assert [r.id for r in got] == ["a", "b"]
    assert got[0].origin.ref == "main"


def test_DuckDB_は開き直しても残る(tmp_path: Path) -> None:
    path = tmp_path / "maps.duckdb"
    s = DuckDbGraphStore(path)
    r = record("x1", "2026-12-14T03:00:00+09:00")
    s.remember(r)
    s.close()
    again = DuckDbGraphStore(path)
    try:
        assert again.records() == [r]
    finally:
        again.close()
