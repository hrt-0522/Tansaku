import pytest

from tansaku.application.usecases.impact import impact
from tansaku.domain.map import CodeMap, Edge, EdgeKind, EdgeStatus, EntryPoint, Node, NodeKind


def graph(*names: str) -> CodeMap:
    return CodeMap(nodes=[Node(n, NodeKind.FUNCTION, n, n + ".py", 1) for n in names])


def call(src: str, dst: str) -> Edge:
    return Edge(src, dst, EdgeKind.CALLS, EdgeStatus.RESOLVED, line=4)


def test_循環を避け複数の経路と候補を入口まで残す() -> None:
    m = graph("start", "a", "b", "end", "other")
    m.entry_points = [EntryPoint("start", "web", "route", "GET", "/")]
    m.edges = [
        call("start", "a"),
        call("start", "b"),
        call("a", "end"),
        call("a", "end"),
        Edge("b", "end", EdgeKind.DEPENDS, EdgeStatus.CANDIDATE, line=3),
        call("end", "a"),
        call("end", "end"),
        Edge("b", None, EdgeKind.CALLS, EdgeStatus.UNRESOLVED, line=8),
        Edge("other", "end", EdgeKind.REFERENCES, EdgeStatus.RESOLVED),
    ]
    result = impact(m, "end")
    assert [(c["id"], c["depth"]) for c in result["callers"]] == [("a", 1), ("b", 1), ("start", 2)]
    assert result["entries"][0]["node_id"] == "start"
    paths = result["callers"][-1]["paths"]
    assert [[s["id"] for s in path] for path in paths] == [["start", "a"], ["start", "b"]]
    assert paths[1][1]["status"] == "candidate"
    assert result["unresolved"] == [{"id": "b", "file": "b.py", "line": 8}]
    assert not result["truncated"]


def test_孤立と入口自身と存在しない点() -> None:
    m = graph("a")
    assert impact(m, "a")["callers"] == []
    assert impact(m, "a")["entries"] == []
    m.entry_points.append(EntryPoint("a", "cli", "main"))
    assert impact(m, "a")["entries"][0]["node_id"] == "a"
    with pytest.raises(KeyError):
        impact(m, "missing")


@pytest.mark.parametrize("chain", [True, False])
def test_大きい地図の深さと件数を制限する(chain: bool) -> None:
    m = graph(*map(str, range(10001)))
    m.edges = [call(str(i + 1), str(i if chain else 0)) for i in range(10000)]
    result = impact(m, "0")
    assert result["truncated"]
    assert len(result["callers"]) == (12 if chain else 100)
