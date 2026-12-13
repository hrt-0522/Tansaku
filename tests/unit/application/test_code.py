"""エディターの見方で使う事実：ファイルの一覧・ファイルの定義と呼び出し・呼ぶ元と呼ぶ先・結べない呼び出し。"""

from pathlib import Path

import pytest

from tansaku.application.usecases import code
from tansaku.domain.map import CodeMap
from tansaku.entrypoints.composition import index

SAMPLE = Path(__file__).parents[2] / "fixtures" / "sample_repo"
M = "sample_app"


@pytest.fixture(scope="module")
def code_map() -> CodeMap:
    return index(SAMPLE)


def test_files_は地図のファイルを場所の順に出す(code_map: CodeMap) -> None:
    files = code.files(code_map)
    paths = [f["path"] for f in files]
    assert paths == sorted(paths)
    main = next(f for f in files if f["path"] == "sample_app/main.py")
    assert main["module"] == f"{M}.main"
    assert main["functions"] == 2
    assert main["aside"] is False


def test_outline_はファイルの定義と_行ごとの呼び出しを出す(code_map: CodeMap) -> None:
    o = code.outline(code_map, "sample_app/main.py")
    assert {d["name"] for d in o["defs"]} >= {"health", "create_order"}
    calls = [c for c in o["calls"] if c["line"] == 18]
    assert any(c["dst"] == f"{M}.services.orders.OrderService.__init__" for c in calls)
    assert all({"raw", "status", "src"} <= c.keys() for c in o["calls"])


def test_outline_で地図に無いファイルは_NotInMap(code_map: CodeMap) -> None:
    with pytest.raises(code.NotInMap):
        code.outline(code_map, "nope.py")


def test_links_は呼ぶ元と呼ぶ先を出す(code_map: CodeMap) -> None:
    got = code.links(code_map, f"{M}.services.orders.OrderService.place")
    assert got["node"]["file"] == "sample_app/services/orders.py"
    assert any(c["src"] == f"{M}.main.create_order" and c["line"] == 19 for c in got["callers"])
    statuses = {c["status"] for c in got["callees"]}
    assert {"resolved", "candidate", "unresolved"} <= statuses
    assert got["callees"] == sorted(got["callees"], key=lambda c: c["line"])


def test_links_で無い点は_KeyError(code_map: CodeMap) -> None:
    with pytest.raises(KeyError):
        code.links(code_map, "nope")


def test_unresolved_は結べない呼び出しを理由と場所つきで出す(code_map: CodeMap) -> None:
    page = code.unresolved(code_map)
    assert page["total"] == 2
    item = next(i for i in page["items"] if i["raw"] == "self.db.save")
    assert item["reason"] == "attribute"
    assert item["file"] == "sample_app/services/orders.py"
    assert item["line"] == 15
    assert item["explain"]


def test_layer_graph_は層どうしのつながりを数え_向きで分ける(code_map: CodeMap) -> None:
    g = code.layer_graph(code_map)
    ids = {ly["id"] for ly in g["layers"]}
    assert {"api", "service"} <= ids
    pairs = {(e["src"], e["dst"]): e for e in g["edges"]}
    assert pairs[("api", "service")]["direction"] == "down"
    assert pairs[("api", "service")]["count"] > 0
    assert pairs[("api", "service")]["examples"][0]["file"]
    assert all(e["direction"] in {"down", "skip", "reverse", "side", "free"} for e in g["edges"])
    assert all(e["src"] != e["dst"] for e in g["edges"])


def test_direction_は順位から向きを決める() -> None:
    assert code.direction(0, 2) == "down"
    assert code.direction(0, 3) == "skip"
    assert code.direction(2, 0) == "reverse"
    assert code.direction(3, 3) == "side"
    assert code.direction(None, 2) == "free"
    assert code.direction(0, 3, "model") == "down"  # データの形は誰が使ってもよい
    assert code.direction(0, 3, "infra") == "skip"
