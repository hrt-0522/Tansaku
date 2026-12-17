"""索引：tree-sitter で読んだ点とつながり。"""

from pathlib import Path

from tansaku.domain.map import CodeMap, Edge
from tansaku.entrypoints.composition import index

M = "sample_app"


def _node_ids(graph: CodeMap, kind: str | None = None) -> set[str]:
    return {n.id for n in graph.nodes if kind is None or n.kind == kind}


def _edges(graph: CodeMap, src: str, kind: str = "calls") -> list[Edge]:
    return [e for e in graph.edges if e.src == src and e.kind == kind]


def _resolved_dsts(graph: CodeMap, src: str, kind: str = "calls") -> set[str | None]:
    return {e.dst for e in _edges(graph, src, kind) if e.status == "resolved"}


def test_modules_classes_functions_are_nodes(graph: CodeMap) -> None:
    assert f"{M}.services.orders" in _node_ids(graph, "module")
    assert f"{M}.routers" in _node_ids(graph, "module")
    assert f"{M}.services.orders.OrderService" in _node_ids(graph, "class")
    functions = _node_ids(graph, "function")
    assert f"{M}.services.orders.OrderService.place" in functions
    assert f"{M}.util.retry.wrapper" in functions
    assert f"{M}.routers.items.read_item" in functions


def test_nodes_have_file_and_lines(graph: CodeMap) -> None:
    node = next(n for n in graph.nodes if n.id == f"{M}.services.items.find")
    assert node.path == "sample_app/services/items.py"
    assert (node.line_start, node.line_end) == (4, 6)


def test_contains_edges(graph: CodeMap) -> None:
    assert f"{M}.services.orders.OrderService.place" in _resolved_dsts(
        graph, f"{M}.services.orders.OrderService", "contains"
    )


def test_imports_resolve_relative_and_external(graph: CodeMap) -> None:
    imports = _edges(graph, f"{M}.routers.items", "imports")
    by_raw = {e.raw: e for e in imports}
    assert by_raw["..services.items"].dst == f"{M}.services.items"
    assert by_raw["..services.items"].status == "resolved"
    assert by_raw["fastapi.APIRouter"].status == "external"


def test_calls_resolved_through_imports_and_aliases(graph: CodeMap) -> None:
    assert _resolved_dsts(graph, f"{M}.routers.items.read_item") == {f"{M}.services.items.find"}
    assert _resolved_dsts(graph, f"{M}.services.items.find") == {
        f"{M}.util.log",
        f"{M}.services.items._load",
    }


def test_self_method_and_local_instance_types(graph: CodeMap) -> None:
    place = _resolved_dsts(graph, f"{M}.services.orders.OrderService.place")
    assert f"{M}.services.orders.OrderService._validate" in place
    assert f"{M}.util.log" in place
    order = _resolved_dsts(graph, f"{M}.main.create_order")
    assert f"{M}.services.orders.OrderService.__init__" in order
    assert f"{M}.services.orders.OrderService.place" in order


def test_builtins_are_external(graph: CodeMap) -> None:
    validate = _edges(graph, f"{M}.services.orders.OrderService._validate")
    assert [(e.raw, e.status) for e in validate] == [("ValueError", "external")]


def test_getattr_with_literal_prefix_gives_candidates(graph: CodeMap) -> None:
    edges = [
        e for e in _edges(graph, f"{M}.services.orders.OrderService.place") if e.reason == "getattr"
    ]
    assert {e.dst for e in edges} == {
        f"{M}.services.orders.OrderService.handle_express",
        f"{M}.services.orders.OrderService.handle_normal",
    }
    assert {e.status for e in edges} == {"candidate"}


def test_dict_dispatch_gives_candidates(graph: CodeMap) -> None:
    edges = [
        e
        for e in _edges(graph, f"{M}.services.orders.OrderService.place")
        if e.reason == "dict_dispatch"
    ]
    assert {e.dst for e in edges} == {
        f"{M}.services.orders._ship_express",
        f"{M}.services.orders._ship_normal",
    }
    assert {e.status for e in edges} == {"candidate"}


def test_unknown_attribute_call_is_kept_unresolved(graph: CodeMap) -> None:
    edges = [
        e
        for e in _edges(graph, f"{M}.services.orders.OrderService.place")
        if e.status == "unresolved"
    ]
    assert [(e.raw, e.reason, e.dst) for e in edges] == [("self.db.save", "attribute", None)]


def test_decorators_are_edges(graph: CodeMap) -> None:
    assert _resolved_dsts(
        graph, f"{M}.services.orders.OrderService.handle_normal", "decorated_by"
    ) == {f"{M}.util.retry"}


def test_module_level_references(graph: CodeMap) -> None:
    assert _resolved_dsts(graph, f"{M}.services.orders", "references") == {
        f"{M}.services.orders._ship_express",
        f"{M}.services.orders._ship_normal",
    }


def test_calling_a_parameter_is_unresolved(graph: CodeMap) -> None:
    edges = _edges(graph, f"{M}.util.retry.wrapper")
    assert [(e.raw, e.status, e.reason) for e in edges] == [("fn", "unresolved", "parameter")]


def test_nested_projects_use_their_own_source_roots() -> None:
    # pyproject.toml・setup.cfg のあるフォルダと、その src/ を名前の根にする
    g = index(Path(__file__).parents[2] / "fixtures" / "nested")
    ids = {n.id for n in g.nodes}
    assert {"mypkg.core.f", "toolpkg.a.g", "tests.test_core.test_f", "run"} <= ids
    calls = {(e.src, e.dst, e.status) for e in g.edges if e.kind == "calls"}
    assert ("tests.test_core.test_f", "mypkg.core.f", "resolved") in calls
    assert ("run", "toolpkg.a.g", "resolved") in calls


def test_無い名前の_import_は結び先なしの未解決にする(tmp_path: Path) -> None:
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "util.py").write_text("def other():\n    return 1\n")
    (pkg / "app.py").write_text("from .util import gone\n")
    m = index(tmp_path)
    edges = [e for e in m.edges if e.src == "pkg.app" and str(e.kind) == "imports"]
    assert [(str(e.status), e.reason, e.dst) for e in edges] == [
        ("unresolved", "missing_symbol", None)
    ]


def test_外のつながりは_指す名前を_target_に残す(graph: CodeMap) -> None:
    validate = _edges(graph, f"{M}.services.orders.OrderService._validate")
    assert [e.target for e in validate] == ["builtins.ValueError"]
    imports = {e.raw: e for e in _edges(graph, f"{M}.routers.items", "imports")}
    assert imports["fastapi.APIRouter"].target == "fastapi.APIRouter"


def test_root_src_py_is_indexed_and_importable(tmp_path: Path) -> None:
    (tmp_path / "src.py").write_text("def run(): pass\n", encoding="utf-8")
    (tmp_path / "main.py").write_text("import src\ndef start(): src.run()\n", encoding="utf-8")

    graph = index(tmp_path)

    assert "src" in _node_ids(graph, "module")
    assert "src.run" in _node_ids(graph, "function")
    assert _resolved_dsts(graph, "main.start") == {"src.run"}
