"""関数が使う型・モデルの定義を、地図から引く（Issue #267）。"""

from pathlib import Path

import pytest

from tansaku.adapters.parsing.scope_python import TreeSitterScopeReader
from tansaku.application.usecases import definitions as uc
from tansaku.application.usecases import narrator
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
