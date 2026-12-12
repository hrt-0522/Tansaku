"""入口：FastAPI のルートと __main__。"""

M = "sample_app"


def test_fastapi_routes(graph):
    routes = {(e.node_id, e.method, e.path) for e in graph.entry_points if e.framework == "fastapi"}
    assert routes == {
        (f"{M}.main.health", "GET", "/health"),
        (f"{M}.main.create_order", "POST", "/orders"),
        (f"{M}.routers.items.read_item", "GET", "/items/{item_id}"),
    }


def test_main_guard_is_entry(graph):
    mains = {e.node_id for e in graph.entry_points if e.framework == "script"}
    assert mains == {f"{M}.cli"}


def test_depends_is_edge(graph):
    deps = [e for e in graph.edges if e.src == f"{M}.main.create_order" and e.kind == "depends"]
    assert [(e.dst, e.status) for e in deps] == [(f"{M}.db.get_db", "resolved")]
