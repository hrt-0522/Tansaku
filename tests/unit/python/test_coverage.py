"""抜けの検査：どの入口からも届かない関数と、決まった手順で付けた手がかり（ADR 0010）。"""

from pathlib import Path

from code_reading_assistant.application.usecases.audit import unreachable_functions
from code_reading_assistant.domain.map import CodeMap
from code_reading_assistant.entrypoints.composition import index

FIXTURES = Path(__file__).parents[2] / "fixtures"
W = "wire_app"
M = "sample_app"


def ids(m: CodeMap) -> set[str]:
    return {u.node_id for u in unreachable_functions(m)}


def test_見本のアプリで届かない関数(graph: CodeMap) -> None:
    assert ids(graph) == {
        f"{M}.util.unused_helper",
        f"{M}.cli.orphan",
        f"{M}.db.Session.save",  # self.db.save が結べないため。スパイクで分かった限界
    }


def test_モジュールの読み込みで動く呼び出しは届く() -> None:
    # main を読み込むと FastAPI(generate_unique_id_function=make_id) が動く
    assert f"{W}.naming.make_id" not in ids(index(FIXTURES / "wiring"))


def test_手がかりが付く() -> None:
    report = {u.node_id: u.hint for u in unreachable_functions(index(FIXTURES / "wiring"))}
    assert report == {
        f"{W}.naming.never": "no_inbound",
        f"{W}.naming.only_from_never": "only_from_unreached",
    }


def test_alembic_の中の関数は届く() -> None:
    unreachable = ids(index(FIXTURES / "wiring"))
    assert f"{W}.alembic.versions.abc123_init._make_table" not in unreachable
    assert f"{W}.alembic.env.run_migrations_online" not in unreachable


def test_ライブラリの公開の_API_から届かないものだけが残る() -> None:
    assert ids(index(FIXTURES / "lib")) == {"libpkg.core.Client._unused", "libpkg.core.internal"}


def test_CLI_の入口から届かないものだけが残る() -> None:
    assert ids(index(FIXTURES / "cli")) == {"cliapp.main.unused"}


def test_並びはいつも同じ(graph: CodeMap) -> None:
    first = [u.node_id for u in unreachable_functions(graph)]
    assert first == sorted(first)
