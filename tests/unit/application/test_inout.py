"""入口の入出力と依存（FR-IO-01・02）。地図だけから数えて出す。"""

import pytest

from tansaku.application.usecases.inout import entry_io
from tansaku.domain.map import CodeMap, Edge, EdgeKind, EdgeStatus, EntryPoint, Node, NodeKind

R = EdgeStatus.RESOLVED


def _map() -> CodeMap:
    def mod(i: str) -> Node:
        return Node(i, NodeKind.MODULE, i, i.replace(".", "/") + ".py")

    def fn(i: str, kind: NodeKind = NodeKind.FUNCTION) -> Node:
        return Node(i, kind, i.rsplit(".", 1)[-1], "x.py", 1, 2, i.rsplit(".", 1)[0])

    def ext(src: str, target: str | None, line: int) -> Edge:
        raw = target.rsplit(".", 1)[-1] + "()" if target else "x()"
        return Edge(
            src, None, EdgeKind.CALLS, EdgeStatus.EXTERNAL, raw=raw, line=line, target=target
        )

    return CodeMap(
        nodes=[
            mod("app.api.routes"),
            mod("app.api.deps"),
            mod("app.crud"),
            mod("app.models"),
            fn("app.api.routes.create"),
            fn("app.api.deps.get_user"),
            fn("app.api.deps.get_db"),
            fn("app.crud.save"),
            fn("app.models.ItemIn", NodeKind.CLASS),
        ],
        edges=[
            Edge(
                "app.api.routes.create",
                "app.models.ItemIn",
                EdgeKind.DEPENDS,
                R,
                "body",
                "ItemIn",
                3,
            ),
            Edge(
                "app.api.routes.create",
                "app.api.deps.get_user",
                EdgeKind.DEPENDS,
                R,
                None,
                "Depends(get_user)",
                3,
            ),
            Edge(
                "app.api.deps.get_user",
                "app.api.deps.get_db",
                EdgeKind.DEPENDS,
                R,
                None,
                "Depends(get_db)",
                9,
            ),
            Edge(
                "app.api.routes.create",
                None,
                EdgeKind.DEPENDS,
                EdgeStatus.UNRESOLVED,
                "depends_implicit",
                "Depends()",
                3,
            ),
            Edge("app.api.routes.create", "app.crud.save", EdgeKind.CALLS, R, line=5),
            ext("app.crud.save", "sqlmodel.Session.add", 20),
            ext("app.crud.save", "sqlmodel.Session.commit", 21),
            ext("app.api.deps.get_db", "sqlmodel.Session", 12),
            ext("app.api.routes.create", "builtins.len", 6),
            ext("app.api.routes.create", None, 7),
            Edge(
                "app.crud.save", None, EdgeKind.CALLS, EdgeStatus.UNRESOLVED, "dynamic", "f()", 22
            ),
        ],
        entry_points=[EntryPoint("app.api.routes.create", "fastapi", "route", "POST", "/items")],
    )


def test_受け取るもの_本文の形と_依存の注入を_たどった深さ付きで出す() -> None:
    io = entry_io(_map(), "app.api.routes.create")
    assert [(r.kind, r.id, r.raw, r.depth) for r in io.receives] == [
        ("body", "app.models.ItemIn", "ItemIn", 1),
        ("depends", "app.api.deps.get_user", "Depends(get_user)", 1),
        ("depends", None, "Depends()", 1),
        ("depends", "app.api.deps.get_db", "Depends(get_db)", 2),
    ]


def test_頼る中のモジュールを_層と届く関数の数で出す() -> None:
    io = entry_io(_map(), "app.api.routes.create")
    assert [(m.module, m.layer, m.functions) for m in io.modules] == [
        ("app.api.routes", "api", 1),
        ("app.api.deps", "deps", 2),
        ("app.crud", "service", 1),
        ("app.models", "model", 1),
    ]


def test_外のライブラリを_一番上の名前でまとめて_呼ぶ数と名前を出す() -> None:
    io = entry_io(_map(), "app.api.routes.create")
    assert [(x.package, x.calls, x.names) for x in io.externals] == [
        ("sqlmodel", 3, ["sqlmodel.Session", "sqlmodel.Session.add", "sqlmodel.Session.commit"]),
        ("builtins", 1, ["builtins.len"]),
        ("?", 1, ["x()"]),
    ]
    assert io.unresolved == 2  # 結べない依存 1 と呼び出し 1。黙って落とさない


def test_入口が地図に無ければ_KeyError() -> None:
    with pytest.raises(KeyError):
        entry_io(_map(), "app.nope")
