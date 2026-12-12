"""DuckDB の置き場：再帰 CTE で流れを追い、届かない関数を出す。"""

M = "sample_app"


def test_trace_from_entry_follows_calls_depends_and_candidates(store):
    rows = store.trace(f"{M}.main.create_order")
    reached = {r.dst for r in rows if r.dst}
    assert {
        f"{M}.db.get_db",
        f"{M}.db.Session",
        f"{M}.services.orders.OrderService.__init__",
        f"{M}.services.orders.OrderService.place",
        f"{M}.services.orders.OrderService._validate",
        f"{M}.services.orders.OrderService.handle_express",
        f"{M}.services.orders._ship_normal",
        f"{M}.util.log",
    } <= reached
    depth = {r.dst: r.depth for r in rows if r.dst}
    assert depth[f"{M}.services.orders.OrderService.place"] == 1
    assert depth[f"{M}.services.orders.OrderService._validate"] == 2


def test_trace_keeps_unresolved_rows(store):
    rows = store.trace(f"{M}.main.create_order")
    assert any(r.status == "unresolved" and r.raw == "self.db.save" for r in rows)


def test_trace_terminates_on_cycles():
    from graph_index_spike.adapters.duckdb_store import DuckDBGraphStore
    from graph_index_spike.domain import Edge, Graph, Node

    nodes = [Node(id=x, kind="function", name=x, path="m.py") for x in "abc"]
    edges = [
        Edge("a", "b", "calls", "resolved"),
        Edge("b", "c", "calls", "resolved"),
        Edge("c", "a", "calls", "resolved"),
    ]
    s = DuckDBGraphStore(":memory:")
    s.save(Graph(nodes=nodes, edges=edges, entry_points=[]))
    assert sorted((r.src, r.dst) for r in s.trace("a")) == [("a", "b"), ("b", "c"), ("c", "a")]


def test_unreachable_functions(store):
    assert set(store.unreachable_functions()) == {
        f"{M}.util.unused_helper",
        f"{M}.cli.orphan",
        f"{M}.db.Session.save",  # self.db.save が結べないため。スパイクで分かった限界
    }


def test_stats(store):
    stats = store.stats()
    assert stats["entry_points"] == 4
    assert stats["calls_unresolved"] == 2  # self.db.save と、引数で渡された fn(...)
    assert 0 < stats["calls_resolved"]
