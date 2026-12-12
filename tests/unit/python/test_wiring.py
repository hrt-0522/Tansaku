"""モジュールの読み込み・pytest の入口と fixture・届かない理由の手がかり。"""

from pathlib import Path

import pytest

from code_reading_assistant.domain.map import CodeMap
from code_reading_assistant.entrypoints.composition import index

W = "wire_app"
FIXTURES = Path(__file__).parents[2] / "fixtures"


@pytest.fixture(scope="module")
def wired() -> CodeMap:
    return index(FIXTURES / "wiring")


def test_pytest_entries(wired: CodeMap) -> None:
    g = wired
    assert {e.node_id for e in g.entry_points if e.framework == "pytest"} == {
        f"{W}.tests.test_main.test_root",
        f"{W}.tests.test_main.TestThing.test_x",
        f"{W}.tests.test_main.test_env",
    }


def test_fixtures_are_depends_by_param_name(wired: CodeMap) -> None:
    g = wired
    deps = {(e.src, e.dst) for e in g.edges if e.kind == "depends" and e.status == "resolved"}
    assert {
        (f"{W}.tests.test_main.test_root", f"{W}.tests.conftest.token"),
        (f"{W}.tests.conftest.token", f"{W}.tests.conftest.client"),
        (f"{W}.tests.test_main.TestThing.test_x", f"{W}.tests.conftest.client"),
    } <= deps


def test_alembic_entries(wired: CodeMap) -> None:
    g = wired
    assert {(e.node_id, e.kind) for e in g.entry_points if e.framework == "alembic"} == {
        (f"{W}.alembic.versions.abc123_init.upgrade", "migration"),
        (f"{W}.alembic.versions.abc123_init.downgrade", "migration"),
        (f"{W}.alembic.env", "env"),
    }
    # _make_table と run_migrations_online が届くことの確かめは #47 で移す


def test_pydantic_validators_run_with_the_model(wired: CodeMap) -> None:
    g = wired
    deps = {(e.src, e.dst, e.reason) for e in g.edges if e.kind == "depends"}
    # FastAPI は本体の型（Item）を作る。pydantic は作るときに validator を呼ぶ
    assert (f"{W}.main.create_item", f"{W}.naming.Item", "body") in deps
    assert (f"{W}.naming.Item", f"{W}.naming.Item.check", "pydantic") in deps


def test_library_public_api_entries() -> None:
    g = index(FIXTURES / "lib")
    assert {e.node_id for e in g.entry_points if e.framework == "library"} == {
        "libpkg.core.Client",
        "libpkg.core.Client.get",
        "libpkg.core.helper",
    }
    # 届かない関数（Client._unused と internal だけ）の確かめは #47 で移す


def test_builtin_and_annotated_fixtures_give_param_types(wired: CodeMap) -> None:
    g = wired
    edges = [e for e in g.edges if e.src == f"{W}.tests.test_main.test_env" and e.kind == "calls"]
    assert {(e.raw, e.status) for e in edges} == {
        ("monkeypatch.setenv", "external"),
        ("tmp_path.joinpath", "external"),
        ("token.upper", "external"),  # fixture の戻り値の型注釈（-> str）から
    }


def test_fastapi_routes_when_fastapi_itself_is_indexed() -> None:
    # FastAPI のリポジトリ自身を読むと、FastAPI は外ではなく中のクラスになる
    g = index(FIXTURES / "selfhost")
    routes = {(e.node_id, e.path) for e in g.entry_points if e.framework == "fastapi"}
    assert routes == {("example.read_x", "/x")}
    deps = {(e.src, e.dst) for e in g.edges if e.kind == "depends" and e.status == "resolved"}
    assert ("example.read_x", "example.get_token") in deps
