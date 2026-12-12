"""置き場の口の約束（docs/architecture/contracts.md）。どの置き場も同じ答えを返す。"""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from code_reading_assistant.adapters.store.duckdb_store import DuckDbGraphStore
from code_reading_assistant.adapters.store.memory import MemoryGraphStore
from code_reading_assistant.application.ports import GraphStore
from code_reading_assistant.domain.map import (
    CodeMap,
    Confidence,
    Edge,
    EdgeKind,
    EdgeStatus,
    EntryPoint,
    MapKey,
    Node,
    NodeKind,
    Origin,
)
from code_reading_assistant.domain.reach import reach

pytestmark = pytest.mark.contract

KEY = MapKey(repo="r", commit="c1", schema_version=1, adapters=("script",))
WALK = frozenset({EdgeKind.CALLS, EdgeKind.DEPENDS})


def node(i: str, kind: NodeKind = NodeKind.FUNCTION, parent: str | None = "m") -> Node:
    return Node(id=i, kind=kind, name=i, path="m.py", line_start=1, line_end=2, parent=parent)


def sample() -> CodeMap:
    return CodeMap(
        nodes=[node("m", NodeKind.MODULE, None)] + [node(x) for x in "abcdef"],
        edges=[
            Edge("m", "a", EdgeKind.CONTAINS, EdgeStatus.RESOLVED),
            Edge("a", "b", EdgeKind.CALLS, EdgeStatus.RESOLVED, line=3),
            Edge("b", "c", EdgeKind.CALLS, EdgeStatus.RESOLVED, line=4),
            Edge("a", "c", EdgeKind.DEPENDS, EdgeStatus.RESOLVED, line=5),
            Edge("c", "a", EdgeKind.CALLS, EdgeStatus.RESOLVED, line=6),
            Edge("c", "d", EdgeKind.CALLS, EdgeStatus.CANDIDATE, reason="getattr", line=7),
            Edge(
                "d",
                "e",
                EdgeKind.CALLS,
                EdgeStatus.CANDIDATE,
                reason="llm",
                origin=Origin.LLM,
                confidence=Confidence.LOW,
            ),
            Edge("d", None, EdgeKind.CALLS, EdgeStatus.UNRESOLVED, reason="dynamic", raw="f()"),
            Edge("e", None, EdgeKind.CALLS, EdgeStatus.EXTERNAL, raw="print"),
            Edge("f", "a", EdgeKind.IMPORTS, EdgeStatus.RESOLVED),
        ],
        entry_points=[
            EntryPoint("a", "script", "main"),
            EntryPoint("f", "fastapi", "route", "GET", "/x"),
        ],
    )


@pytest.fixture(params=["memory", "duckdb"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[GraphStore]:
    makers: dict[str, Callable[[], GraphStore]] = {
        "memory": MemoryGraphStore,
        "duckdb": lambda: DuckDbGraphStore(tmp_path / "map.duckdb"),
    }
    s = makers[request.param]()
    yield s
    s.close()


def as_sets(m: CodeMap) -> tuple[set[Node], set[Edge], set[EntryPoint]]:
    return set(m.nodes), set(m.edges), set(m.entry_points)


def test_残した地図をそのまま読める(store: GraphStore) -> None:
    store.save(KEY, sample())
    loaded = store.load(KEY)
    assert loaded is not None
    assert as_sets(loaded) == as_sets(sample())


def test_無い地図は空で返る(store: GraphStore) -> None:
    assert store.load(KEY) is None
    assert not store.has(KEY)


def test_鍵ごとに別の地図(store: GraphStore) -> None:
    other = MapKey(repo="r", commit="c2", schema_version=1, adapters=("script",))
    store.save(KEY, sample())
    store.save(other, CodeMap(nodes=[node("m", NodeKind.MODULE, None)]))
    assert store.has(KEY) and store.has(other)
    loaded = store.load(other)
    assert loaded is not None and len(loaded.nodes) == 1
    loaded_key = store.load(KEY)
    assert loaded_key is not None and len(loaded_key.nodes) == 7


def test_同じ鍵で残すと置き換わる(store: GraphStore) -> None:
    store.save(KEY, sample())
    store.save(KEY, CodeMap(nodes=[node("m", NodeKind.MODULE, None)]))
    loaded = store.load(KEY)
    assert loaded is not None and len(loaded.nodes) == 1 and loaded.edges == []


@pytest.mark.parametrize("entries", [["a"], ["f"], ["a", "f"], ["d"]])
@pytest.mark.parametrize("max_depth", [None, 1, 2])
def test_たどる答えは_domain_の手順と同じ(
    store: GraphStore, entries: list[str], max_depth: int | None
) -> None:
    store.save(KEY, sample())
    assert store.reach(KEY, entries, WALK, max_depth=max_depth) == reach(
        sample(), entries, WALK, max_depth=max_depth
    )


def test_種類を替えてたどれる(store: GraphStore) -> None:
    store.save(KEY, sample())
    kinds = frozenset({EdgeKind.IMPORTS, EdgeKind.CALLS})
    assert store.reach(KEY, ["f"], kinds) == reach(sample(), ["f"], kinds)


def test_無い地図はたどれない(store: GraphStore) -> None:
    with pytest.raises(KeyError):
        store.reach(KEY, ["a"], WALK)
