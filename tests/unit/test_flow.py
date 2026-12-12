"""案内役：入口から流れを取り出す（docs/design/overview.md の 3）。"""

from code_reading_assistant.application.usecases.flow import flow
from code_reading_assistant.domain.map import CodeMap, Edge, EdgeKind, EdgeStatus, Node, NodeKind


def n(i: str) -> Node:
    return Node(id=i, kind=NodeKind.FUNCTION, name=i, path="m.py")


def test_流れは深さの順で_結べないつながりも残す() -> None:
    m = CodeMap(
        nodes=[n("a"), n("b"), n("c")],
        edges=[
            Edge("a", "b", EdgeKind.CALLS, EdgeStatus.RESOLVED, line=2),
            Edge(
                "b",
                None,
                EdgeKind.CALLS,
                EdgeStatus.UNRESOLVED,
                reason="getattr",
                raw="g()",
                line=5,
            ),
            Edge("b", "c", EdgeKind.DEPENDS, EdgeStatus.RESOLVED, line=4),
            Edge("a", None, EdgeKind.CALLS, EdgeStatus.EXTERNAL, raw="print", line=3),
            Edge("c", "a", EdgeKind.CALLS, EdgeStatus.RESOLVED, line=9),
            Edge("a", "b", EdgeKind.IMPORTS, EdgeStatus.RESOLVED, line=1),
        ],
    )
    rows = [(r.depth, r.edge.src, r.edge.dst, r.edge.status) for r in flow(m, "a")]
    assert rows == [
        (1, "a", "b", EdgeStatus.RESOLVED),
        (1, "a", None, EdgeStatus.EXTERNAL),
        (2, "b", "c", EdgeStatus.RESOLVED),
        (2, "b", None, EdgeStatus.UNRESOLVED),
        (3, "c", "a", EdgeStatus.RESOLVED),
    ]


def test_深さの上限で止まる() -> None:
    m = CodeMap(
        nodes=[n("a"), n("b"), n("c")],
        edges=[
            Edge("a", "b", EdgeKind.CALLS, EdgeStatus.RESOLVED),
            Edge("b", "c", EdgeKind.CALLS, EdgeStatus.RESOLVED),
        ],
    )
    assert [(r.edge.src, r.edge.dst) for r in flow(m, "a", max_depth=1)] == [("a", "b")]


def test_無い入口は_KeyError() -> None:
    import pytest

    with pytest.raises(KeyError):
        flow(CodeMap(nodes=[n("a")]), "zzz")
