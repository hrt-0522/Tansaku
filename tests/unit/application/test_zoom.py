"""流れを段で絞る（FR-FL-02・03）。段 1 は層をまたぐ呼び出しだけ、段 2 は関数を全部。"""

import pytest

from tansaku.application.usecases.zoom import ZoomNotReady, zoom_flow
from tansaku.domain.map import CodeMap, Edge, EdgeKind, EdgeStatus, Node, NodeKind


def _map() -> CodeMap:
    def mod(i: str) -> Node:
        return Node(i, NodeKind.MODULE, i, i.replace(".", "/") + ".py")

    def fn(i: str) -> Node:
        return Node(i, NodeKind.FUNCTION, i.rsplit(".", 1)[-1], "x.py", 1, 2, i.rsplit(".", 1)[0])

    def call(a: str, b: str | None, line: int, status: EdgeStatus = EdgeStatus.RESOLVED) -> Edge:
        reason = None if status is EdgeStatus.RESOLVED else "x"
        raw = None if b else "ext()"
        return Edge(a, b, EdgeKind.CALLS, status, reason=reason, raw=raw, line=line)

    return CodeMap(
        nodes=[
            mod("app.api"),
            mod("app.crud"),
            mod("app.core"),
            fn("app.api.r"),
            fn("app.api.helper"),
            fn("app.crud.c"),
            fn("app.crud.d"),
            fn("app.core.x"),
        ],
        edges=[
            call("app.api.r", "app.api.helper", 2),
            call("app.api.helper", "app.crud.c", 3),
            call("app.crud.c", "app.crud.d", 4),
            call("app.crud.d", "app.core.x", 5),
            call("app.crud.c", None, 6, EdgeStatus.EXTERNAL),
        ],
    )


def test_段_1_は層をまたぐ呼び出しだけを_見える点につなぎ直して出す() -> None:
    z = zoom_flow(_map(), "app.api.r", zoom=1)
    assert [(r.src, r.dst, r.via) for r in z.rows] == [
        ("app.api.r", "app.crud.c", "app.api.helper"),
        ("app.crud.c", "app.core.x", "app.crud.d"),
    ]
    assert [r.depth for r in z.rows] == [1, 2]
    assert z.hidden == 3  # 段 1 で出さなかったつながり（同じ層の中・外）


def test_段_2_は関数を全部出し_外の呼び出しは畳んで数える() -> None:
    z = zoom_flow(_map(), "app.api.r", zoom=2)
    assert len(z.rows) == 4
    assert all(r.via is None for r in z.rows)
    assert z.collapsed == {"external": 1}


def test_段_2_で外も出せる() -> None:
    z = zoom_flow(_map(), "app.api.r", zoom=2, external=True)
    assert len(z.rows) == 5
    assert z.collapsed == {}


def test_段_3_はまだ() -> None:
    with pytest.raises(ZoomNotReady):
        zoom_flow(_map(), "app.api.r", zoom=3)


def test_無い入口は_KeyError() -> None:
    with pytest.raises(KeyError):
        zoom_flow(_map(), "nope", zoom=1)
