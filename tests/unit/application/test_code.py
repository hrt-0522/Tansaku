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


def _read(rel: str) -> str:
    return (SAMPLE / rel).read_text()


def _reader():  # type: ignore[no-untyped-def]
    from tansaku.adapters.parsing.scope_python import TreeSitterScopeReader

    return TreeSitterScopeReader()


def test_inside_は関数の引数と中の変数と_self_の属性を出す(code_map: CodeMap) -> None:
    got = code.inside(code_map, f"{M}.services.orders.OrderService.place", _read, _reader())
    assert got["kind"] == "function"
    assert got["node"]["file"] == "sample_app/services/orders.py"
    assert [p["name"] for p in got["params"]] == ["self", "payload"]
    assert _named(got["params"], "payload")["used"] == [9, 10, 12, 13, 15]
    assert {v["name"]: v["kind"] for v in got["locals"]} == {"kind": "assign", "handler": "assign"}
    assert _named(got["locals"], "kind")["used"] == [11, 13]
    assert {a["name"] for a in got["attrs"]} == {"db", "_validate"}
    assert (
        _named(got["attrs"], "_validate")["method"] == f"{M}.services.orders.OrderService._validate"
    )
    assert _named(got["attrs"], "db")["method"] is None
    assert got["returns"] == [15]


def test_inside_はクラスのメソッドを___init___を先にして_属性と一緒に出す(
    code_map: CodeMap,
) -> None:
    got = code.inside(code_map, f"{M}.services.orders.OrderService", _read, _reader())
    assert got["kind"] == "class"
    names = [m["name"] for m in got["methods"]]
    assert names[0] == "__init__"
    assert names[1:] == ["place", "_validate", "handle_express", "handle_normal"]
    place = got["methods"][1]
    assert place["params"] == ["payload"]  # self は出さない
    assert place["id"] == f"{M}.services.orders.OrderService.place"
    db = _named(got["attrs"], "db")
    assert db["set_in"] == [{"line": 6, "method": "__init__"}]
    assert db["used"] == [15]


def test_inside_で地図に無い点は_KeyError(code_map: CodeMap) -> None:
    with pytest.raises(KeyError):
        code.inside(code_map, "nope", _read, _reader())


def _named(items: list[dict], name: str) -> dict:  # type: ignore[type-arg]
    return next(v for v in items if v["name"] == name)


def test_inside_は_staticmethod_の最初の引数を_self_とみなさない(tmp_path: Path) -> None:
    from tansaku.adapters.parsing.scope_python import TreeSitterScopeReader

    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("")
    (tmp_path / "pkg" / "a.py").write_text(
        "class P:\n    @staticmethod\n    def skip(rel):\n        return rel\n\n"
        "    def run(self, *xs, **kw):\n        return self.skip(xs)\n"
    )
    m = index(tmp_path)

    def read(rel: str) -> str:
        return (tmp_path / rel).read_text()

    got = code.inside(m, "pkg.a.P", read, TreeSitterScopeReader())
    assert {x["name"]: x["params"] for x in got["methods"]} == {
        "skip": ["rel"],
        "run": ["*xs", "**kw"],
    }
    assert code.inside(m, "pkg.a.P.skip", read, TreeSitterScopeReader())["owner"] is None
