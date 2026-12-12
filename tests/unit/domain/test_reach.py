"""入口から地図をたどる（置き場に寄らない手順。DuckDB の置き場と答えを比べる元）。"""

from code_reading_assistant.domain.map import CodeMap, Edge, EdgeKind, EdgeStatus, Node, NodeKind
from code_reading_assistant.domain.reach import reach

WALK = frozenset({EdgeKind.CALLS, EdgeKind.DEPENDS})


def n(i: str) -> Node:
    return Node(id=i, kind=NodeKind.FUNCTION, name=i, path="m.py")


def e(s: str, d: str | None, kind: EdgeKind = EdgeKind.CALLS) -> Edge:
    status = EdgeStatus.RESOLVED if d else EdgeStatus.UNRESOLVED
    return Edge(src=s, dst=d, kind=kind, status=status, reason=None if d else "x")


def test_最短の深さで1回ずつ届く() -> None:
    m = CodeMap(
        nodes=[n(x) for x in "abcd"],
        edges=[e("a", "b"), e("b", "c"), e("a", "c"), e("c", "d")],
    )
    assert reach(m, ["a"], WALK) == {"a": 0, "b": 1, "c": 1, "d": 2}


def test_輪になっていても止まる() -> None:
    m = CodeMap(nodes=[n("a"), n("b")], edges=[e("a", "b"), e("b", "a")])
    assert reach(m, ["a"], WALK) == {"a": 0, "b": 1}


def test_選んだ種類のつながりだけをたどる() -> None:
    m = CodeMap(nodes=[n("a"), n("b")], edges=[e("a", "b", EdgeKind.IMPORTS)])
    assert reach(m, ["a"], WALK) == {"a": 0}


def test_結び先の無いつながりは飛ばす() -> None:
    m = CodeMap(nodes=[n("a")], edges=[e("a", None)])
    assert reach(m, ["a"], WALK) == {"a": 0}


def test_候補もたどる() -> None:
    cand = Edge(
        src="a", dst="b", kind=EdgeKind.CALLS, status=EdgeStatus.CANDIDATE, reason="getattr"
    )
    m = CodeMap(nodes=[n("a"), n("b")], edges=[cand])
    assert reach(m, ["a"], WALK) == {"a": 0, "b": 1}


def test_深さの上限で止まる() -> None:
    m = CodeMap(nodes=[n(x) for x in "abc"], edges=[e("a", "b"), e("b", "c")])
    assert reach(m, ["a"], WALK, max_depth=1) == {"a": 0, "b": 1}


def test_入口が複数なら近い方の深さ() -> None:
    m = CodeMap(nodes=[n(x) for x in "abc"], edges=[e("a", "b"), e("b", "c")])
    assert reach(m, ["a", "c"], WALK) == {"a": 0, "b": 1, "c": 0}
