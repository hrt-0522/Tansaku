"""モジュールの読み込み・pytest の入口と fixture・届かない理由の手がかり。"""

from pathlib import Path

import pytest

from graph_index_spike.adapters.duckdb_store import DuckDBGraphStore
from graph_index_spike.application import index_repository

W = "wire_app"


@pytest.fixture(scope="module")
def wired():
    g = index_repository(Path(__file__).parent / "fixtures_wiring")
    s = DuckDBGraphStore(":memory:")
    s.save(g)
    yield g, s
    s.close()


def test_pytest_entries(wired):
    g, _ = wired
    assert {e.node_id for e in g.entry_points if e.framework == "pytest"} == {
        f"{W}.tests.test_main.test_root",
        f"{W}.tests.test_main.TestThing.test_x",
        f"{W}.tests.test_main.test_env",
    }


def test_fixtures_are_depends_by_param_name(wired):
    g, _ = wired
    deps = {(e.src, e.dst) for e in g.edges if e.kind == "depends" and e.status == "resolved"}
    assert {
        (f"{W}.tests.test_main.test_root", f"{W}.tests.conftest.token"),
        (f"{W}.tests.conftest.token", f"{W}.tests.conftest.client"),
        (f"{W}.tests.test_main.TestThing.test_x", f"{W}.tests.conftest.client"),
    } <= deps


def test_module_level_wiring_counts_as_reached(wired):
    # main を読み込むと FastAPI(generate_unique_id_function=make_id) が動く
    _, s = wired
    assert f"{W}.naming.make_id" not in s.unreachable_functions()


def test_unreachable_with_hints(wired):
    _, s = wired
    assert dict(s.unreachable_report()) == {
        f"{W}.naming.never": "no_inbound",
        f"{W}.naming.only_from_never": "only_from_unreached",
    }


def test_alembic_entries(wired):
    g, s = wired
    assert {(e.node_id, e.kind) for e in g.entry_points if e.framework == "alembic"} == {
        (f"{W}.alembic.versions.abc123_init.upgrade", "migration"),
        (f"{W}.alembic.versions.abc123_init.downgrade", "migration"),
        (f"{W}.alembic.env", "env"),
    }
    unreachable = s.unreachable_functions()
    assert f"{W}.alembic.versions.abc123_init._make_table" not in unreachable
    assert f"{W}.alembic.env.run_migrations_online" not in unreachable


def test_pydantic_validators_run_with_the_model(wired):
    g, _ = wired
    deps = {(e.src, e.dst, e.reason) for e in g.edges if e.kind == "depends"}
    # FastAPI は本体の型（Item）を作る。pydantic は作るときに validator を呼ぶ
    assert (f"{W}.main.create_item", f"{W}.naming.Item", "body") in deps
    assert (f"{W}.naming.Item", f"{W}.naming.Item.check", "pydantic") in deps


def test_library_public_api_entries():
    from graph_index_spike.adapters.duckdb_store import DuckDBGraphStore

    g = index_repository(Path(__file__).parent / "fixtures_lib")
    assert {e.node_id for e in g.entry_points if e.framework == "library"} == {
        "libpkg.core.Client",
        "libpkg.core.Client.get",
        "libpkg.core.helper",
    }
    s = DuckDBGraphStore(":memory:")
    s.save(g)
    assert s.unreachable_functions() == ["libpkg.core.Client._unused", "libpkg.core.internal"]


def test_builtin_and_annotated_fixtures_give_param_types(wired):
    g, _ = wired
    edges = [e for e in g.edges if e.src == f"{W}.tests.test_main.test_env" and e.kind == "calls"]
    assert {(e.raw, e.status) for e in edges} == {
        ("monkeypatch.setenv", "external"),
        ("tmp_path.joinpath", "external"),
        ("token.upper", "external"),  # fixture の戻り値の型注釈（-> str）から
    }


def test_fastapi_routes_when_fastapi_itself_is_indexed():
    # FastAPI のリポジトリ自身を読むと、FastAPI は外ではなく中のクラスになる
    g = index_repository(Path(__file__).parent / "fixtures_selfhost")
    routes = {(e.node_id, e.path) for e in g.entry_points if e.framework == "fastapi"}
    assert routes == {("example.read_x", "/x")}
    deps = {(e.src, e.dst) for e in g.edges if e.kind == "depends" and e.status == "resolved"}
    assert ("example.read_x", "example.get_token") in deps
