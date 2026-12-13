"""機能一覧と層の分け方を、LLM を使わずに地図から出す（FR-FT-02・FR-FT-03・FR-AR-01）。"""

from pathlib import Path

import pytest

from tansaku.application.usecases.architecture import (
    UNCLASSIFIED,
    classify_module,
    features,
    layers,
)
from tansaku.domain.map import CodeMap
from tansaku.entrypoints.composition import index

SAMPLE = Path(__file__).parents[2] / "fixtures" / "sample_repo"
M = "sample_app"


@pytest.fixture(scope="module")
def code_map() -> CodeMap:
    return index(SAMPLE)


def test_どの入口もちょうど_1_つの機能に入る(code_map: CodeMap) -> None:
    fs = features(code_map)
    placed = [e for f in fs for e in f.entries]
    assert sorted(placed) == sorted(e.node_id for e in code_map.entry_points)


def test_機能は入口のモジュールでまとめる(code_map: CodeMap) -> None:
    fs = {f.module: f for f in features(code_map)}
    main = fs[f"{M}.main"]
    assert sorted(main.entries) == [f"{M}.main.create_order", f"{M}.main.health"]
    assert main.named_by == "program"
    assert main.name == "main"
    assert fs[f"{M}.routers.items"].name == "routers.items"


def test_機能は届く関数の数を持つ(code_map: CodeMap) -> None:
    fs = {f.module: f for f in features(code_map)}
    assert fs[f"{M}.main"].reach > fs[f"{M}.routers.items"].reach >= 1


def test_機能の並びはいつも同じ(code_map: CodeMap) -> None:
    assert [f.id for f in features(code_map)] == [f.id for f in features(code_map)]


@pytest.mark.parametrize(
    ("module", "layer"),
    [
        ("app.api.routes.users", "api"),
        ("app.api.deps", "deps"),
        ("app.crud", "service"),
        ("app.services.orders", "service"),
        ("app.models", "model"),
        ("app.schemas.user", "model"),
        ("app.core.security", "infra"),
        ("app.db", "infra"),
        ("app.alembic.versions.e24_init", "migration"),
        ("tests.api.test_users", "test"),
        ("pkg.test_things", "test"),
        ("app.main", UNCLASSIFIED),
    ],
)
def test_モジュールの名前から層を決める(module: str, layer: str) -> None:
    assert classify_module(module) == layer


def test_入口を持つモジュールは名前で決まらなくても_API(code_map: CodeMap) -> None:
    view = layers(code_map)
    api = next(ly for ly in view.layers if ly.id == "api")
    assert f"{M}.main" in api.modules
    assert f"{M}.routers.items" in api.modules


def test_どのモジュールもちょうど_1_つの層に入る(code_map: CodeMap) -> None:
    view = layers(code_map)
    placed = [m for ly in view.layers for m in ly.modules]
    modules = sorted(n.id for n in code_map.nodes if str(n.kind) == "module")
    assert sorted(placed) == modules


def test_層の向きに逆らう呼び出しを数える() -> None:
    from tansaku.domain.map import Edge, EdgeKind, EdgeStatus, Node, NodeKind

    def mod(i: str) -> Node:
        return Node(i, NodeKind.MODULE, i.rsplit(".", 1)[-1], i.replace(".", "/") + ".py")

    def fn(i: str, parent: str) -> Node:
        return Node(i, NodeKind.FUNCTION, i.rsplit(".", 1)[-1], "x.py", 1, 2, parent)

    m = CodeMap(
        nodes=[
            mod("app.api.routes"),
            mod("app.crud"),
            fn("app.api.routes.r", "app.api.routes"),
            fn("app.crud.c", "app.crud"),
        ],
        edges=[
            Edge("app.api.routes.r", "app.crud.c", EdgeKind.CALLS, EdgeStatus.RESOLVED, line=3),
            Edge("app.crud.c", "app.api.routes.r", EdgeKind.CALLS, EdgeStatus.RESOLVED, line=5),
        ],
    )
    view = layers(m)
    assert [(v.src, v.dst) for v in view.violations] == [("app.crud.c", "app.api.routes.r")]
