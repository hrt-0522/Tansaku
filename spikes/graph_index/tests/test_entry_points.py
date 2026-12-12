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


def test_cli_entries():
    from pathlib import Path

    from graph_index_spike.adapters.duckdb_store import DuckDBGraphStore
    from graph_index_spike.application import index_repository

    g = index_repository(Path(__file__).parent / "fixtures_cli")
    assert {(e.node_id, e.framework) for e in g.entry_points} == {
        ("cliapp.tcli.hello", "typer"),
        ("cliapp.tcli.main_cb", "typer"),
        ("cliapp.ccli.cli", "click"),
        ("cliapp.ccli.sync", "click"),
        ("cliapp.ccli.single", "click"),
        ("cliapp.main.run", "project_scripts"),
    }
    s = DuckDBGraphStore(":memory:")
    s.save(g)
    assert s.unreachable_functions() == ["cliapp.main.unused"]
