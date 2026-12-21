"""関数が使う型・モデルの定義を、地図から引く（Issue #267）。"""

from pathlib import Path

import pytest

from tansaku.adapters.parsing.scope_python import TreeSitterScopeReader
from tansaku.application.usecases import chapter_input, narrator
from tansaku.application.usecases import definitions as uc
from tansaku.application.usecases.course import course
from tansaku.domain.map import CodeMap
from tansaku.entrypoints.composition import index

SAMPLE = Path(__file__).parents[2] / "fixtures" / "sample_repo"


@pytest.fixture(scope="module")
def code_map() -> CodeMap:
    return index(SAMPLE)


def _read(rel: str) -> str:
    return (SAMPLE / rel).read_text()


def test_import_したクラスを_本文の名前から結ぶ(code_map: CodeMap) -> None:
    src = "def create_order(payload: dict, db=Depends(get_db)):\n    svc = OrderService(db)\n"
    assert uc.used_classes(code_map, "sample_app.main.create_order", src) == [
        "sample_app.services.orders.OrderService"
    ]


def test_地図に無い名前や_クラスでない名前は結ばない(code_map: CodeMap) -> None:
    src = "def f(x: dict) -> Ghost:\n    return get_db(Depends)\n"
    assert uc.used_classes(code_map, "sample_app.main.create_order", src) == []


def test_同じモジュールのクラスも結ぶ(code_map: CodeMap) -> None:
    src = "def g():\n    return OrderService(None)\n"
    assert uc.used_classes(code_map, "sample_app.services.orders._ship_express", src) == [
        "sample_app.services.orders.OrderService"
    ]


def test_章の材料に_使う定義の本文を_1_回ずつ添える(code_map: CodeMap) -> None:
    c = course(code_map)
    ch = next(x for x in c.chapters if x.title == "POST /orders")
    pack = narrator.chapter_pack(ch, _read, TreeSitterScopeReader(), course_=c, code_map=code_map)
    ids = [d["id"] for d in pack["definitions"]]
    assert ids.count("sample_app.services.orders.OrderService") == 1
    d = next(x for x in pack["definitions"] if x["id"].endswith("OrderService"))
    assert "class OrderService" in d["source"]


def test_ソースを送らないときは定義を添えない(code_map: CodeMap) -> None:
    c = course(code_map)
    ch = next(x for x in c.chapters if x.title == "POST /orders")
    pack = narrator.chapter_pack(ch, None, None, course_=c, code_map=code_map)
    assert "definitions" not in pack


@pytest.fixture(scope="module")
def tiny(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, CodeMap]:
    root = tmp_path_factory.mktemp("tiny")
    app = root / "app"
    app.mkdir()
    (app / "__init__.py").write_text("")
    (app / "models.py").write_text(
        "class Base:\n    email: str\n\n\nclass Mid(Base):\n    name: str\n\n\n"
        "class Child(Mid):\n    password: str\n"
    )
    (app / "deps.py").write_text(
        "from typing import Annotated\n\nSessionDep = Annotated[\n    int,\n    'session',\n]\n"
    )
    (app / "main.py").write_text(
        "from app.deps import SessionDep\nfrom app.models import Child\n\n\n"
        "def run(session: SessionDep, body: Child) -> None:\n    return None\n"
    )
    return root, index(root)


def test_親クラスも_地図にある所までたどる(tiny: tuple[Path, CodeMap]) -> None:
    root, m = tiny
    src = (root / "app" / "main.py").read_text()
    run = next(n.id for n in m.nodes if n.name == "run")
    got = uc.used_classes(m, run, src)
    assert [g.rsplit(".", 1)[-1] for g in got[:1]] == ["Child"]
    bases = uc.bases_of(m, got[0], lambda rel: (root / rel).read_text())
    assert [b.rsplit(".", 1)[-1] for b in bases] == ["Mid", "Base"]


def test_import_した型の別名は_代入の文を渡す(tiny: tuple[Path, CodeMap]) -> None:
    root, m = tiny
    src = (root / "app" / "main.py").read_text()
    run = next(n.id for n in m.nodes if n.name == "run")
    got = uc.used_aliases(m, run, src, lambda rel: (root / rel).read_text())
    assert len(got) == 1
    name, text = got[0]
    assert name.endswith("deps.SessionDep")
    assert text.startswith("3|SessionDep = Annotated[") and text.rstrip().endswith("]")


def test_章の材料に_使うクラスの親と_型の別名も入る(tiny: tuple[Path, CodeMap]) -> None:
    root, m = tiny
    run = next(n for n in m.nodes if n.name == "run")
    rows = [
        {
            "order": 1,
            "node_id": run.id,
            "file": run.path,
            "line": run.line_start,
            "line_end": run.line_end,
        }
    ]
    pack: dict[str, object] = {}
    chapter_input._add_definitions(pack, rows, [1], lambda rel: (root / rel).read_text(), m)
    ids = [d["id"].rsplit(".", 1)[-1] for d in pack["definitions"]]  # type: ignore[attr-defined]
    vias = [d.get("via") for d in pack["definitions"]]  # type: ignore[attr-defined]
    assert vias == ["alias", None, "base", "base"]
    assert ids == ["SessionDep", "Child", "Mid", "Base"]
