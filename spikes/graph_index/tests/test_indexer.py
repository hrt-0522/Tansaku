"""索引：tree-sitter で読んだ点とつながり。"""

M = "sample_app"


def _node_ids(graph, kind=None):
    return {n.id for n in graph.nodes if kind is None or n.kind == kind}


def _edges(graph, src, kind="calls"):
    return [e for e in graph.edges if e.src == src and e.kind == kind]


def _resolved_dsts(graph, src, kind="calls"):
    return {e.dst for e in _edges(graph, src, kind) if e.status == "resolved"}


def test_modules_classes_functions_are_nodes(graph):
    assert f"{M}.services.orders" in _node_ids(graph, "module")
    assert f"{M}.routers" in _node_ids(graph, "module")
    assert f"{M}.services.orders.OrderService" in _node_ids(graph, "class")
    functions = _node_ids(graph, "function")
    assert f"{M}.services.orders.OrderService.place" in functions
    assert f"{M}.util.retry.wrapper" in functions
    assert f"{M}.routers.items.read_item" in functions


def test_nodes_have_file_and_lines(graph):
    node = next(n for n in graph.nodes if n.id == f"{M}.services.items.find")
    assert node.path == "sample_app/services/items.py"
    assert (node.line_start, node.line_end) == (4, 6)


def test_contains_edges(graph):
    assert f"{M}.services.orders.OrderService.place" in _resolved_dsts(
        graph, f"{M}.services.orders.OrderService", "contains"
    )


def test_imports_resolve_relative_and_external(graph):
    imports = _edges(graph, f"{M}.routers.items", "imports")
    by_raw = {e.raw: e for e in imports}
    assert by_raw["..services.items"].dst == f"{M}.services.items"
    assert by_raw["..services.items"].status == "resolved"
    assert by_raw["fastapi.APIRouter"].status == "external"


def test_calls_resolved_through_imports_and_aliases(graph):
    assert _resolved_dsts(graph, f"{M}.routers.items.read_item") == {f"{M}.services.items.find"}
    assert _resolved_dsts(graph, f"{M}.services.items.find") == {
        f"{M}.util.log",
        f"{M}.services.items._load",
    }


def test_self_method_and_local_instance_types(graph):
    place = _resolved_dsts(graph, f"{M}.services.orders.OrderService.place")
    assert f"{M}.services.orders.OrderService._validate" in place
    assert f"{M}.util.log" in place
    order = _resolved_dsts(graph, f"{M}.main.create_order")
    assert f"{M}.services.orders.OrderService.__init__" in order
    assert f"{M}.services.orders.OrderService.place" in order


def test_builtins_are_external(graph):
    validate = _edges(graph, f"{M}.services.orders.OrderService._validate")
    assert [(e.raw, e.status) for e in validate] == [("ValueError", "external")]


def test_getattr_with_literal_prefix_gives_candidates(graph):
    edges = [
        e for e in _edges(graph, f"{M}.services.orders.OrderService.place") if e.reason == "getattr"
    ]
    assert {e.dst for e in edges} == {
        f"{M}.services.orders.OrderService.handle_express",
        f"{M}.services.orders.OrderService.handle_normal",
    }
    assert {e.status for e in edges} == {"candidate"}


def test_dict_dispatch_gives_candidates(graph):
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


def test_unknown_attribute_call_is_kept_unresolved(graph):
    edges = [
        e
        for e in _edges(graph, f"{M}.services.orders.OrderService.place")
        if e.status == "unresolved"
    ]
    assert [(e.raw, e.reason, e.dst) for e in edges] == [("self.db.save", "attribute", None)]


def test_decorators_are_edges(graph):
    assert _resolved_dsts(
        graph, f"{M}.services.orders.OrderService.handle_normal", "decorated_by"
    ) == {f"{M}.util.retry"}


def test_module_level_references(graph):
    assert _resolved_dsts(graph, f"{M}.services.orders", "references") == {
        f"{M}.services.orders._ship_express",
        f"{M}.services.orders._ship_normal",
    }


def test_calling_a_parameter_is_unresolved(graph):
    edges = _edges(graph, f"{M}.util.retry.wrapper")
    assert [(e.raw, e.status, e.reason) for e in edges] == [("fn", "unresolved", "parameter")]


def test_nested_projects_use_their_own_source_roots():
    # pyproject.toml・setup.cfg のあるフォルダと、その src/ を名前の根にする
    from pathlib import Path

    from graph_index_spike.application import index_repository

    g = index_repository(Path(__file__).parent / "fixtures_nested")
    ids = {n.id for n in g.nodes}
    assert {"mypkg.core.f", "toolpkg.a.g", "tests.test_core.test_f", "run"} <= ids
    calls = {(e.src, e.dst, e.status) for e in g.edges if e.kind == "calls"}
    assert ("tests.test_core.test_f", "mypkg.core.f", "resolved") in calls
    assert ("run", "toolpkg.a.g", "resolved") in calls
