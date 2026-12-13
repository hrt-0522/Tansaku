"""入口（Web・CLI・MCP）が同じ形で使う操作：数・入口・流れ・届かない関数。"""

from pathlib import Path

import pytest

from tansaku.application.usecases import operations as ops
from tansaku.domain.map import CodeMap
from tansaku.entrypoints.composition import index

SAMPLE = Path(__file__).parents[2] / "fixtures" / "sample_repo"
M = "sample_app"


@pytest.fixture(scope="module")
def code_map() -> CodeMap:
    return index(SAMPLE)


def test_summary_は地図の数を出す(code_map: CodeMap) -> None:
    s = ops.summary(code_map)
    assert s["entry_points"] == 4
    assert s["calls"]["unresolved"] == 2
    assert s["unreached_functions"] == 3
    assert s["files"] == sum(1 for n in code_map.nodes if str(n.kind) == "module")
    assert sum(s["frameworks"].values()) == 4


def test_entries_は上限で切り_総数を出す(code_map: CodeMap) -> None:
    page = ops.entries(code_map, limit=2)
    assert page["total"] == 4
    assert len(page["items"]) == 2
    rest = ops.entries(code_map, offset=2, limit=2)
    ids = [e["node_id"] for e in page["items"] + rest["items"]]
    assert len(set(ids)) == 4


def test_entries_はファイルと行を持つ(code_map: CodeMap) -> None:
    items = ops.entries(code_map)["items"]
    create = next(e for e in items if e["node_id"] == f"{M}.main.create_order")
    assert create["method"] == "POST"
    assert create["file"].endswith("main.py")
    assert create["line"] > 0


def test_entries_はフレームワークで絞れる(code_map: CodeMap) -> None:
    page = ops.entries(code_map, framework="fastapi")
    assert page["total"] >= 1
    assert all(e["framework"] == "fastapi" for e in page["items"])


def test_flow_view_は流れと点の場所を出す(code_map: CodeMap) -> None:
    view = ops.flow_view(code_map, f"{M}.main.create_order")
    assert view["entry"]["id"] == f"{M}.main.create_order"
    assert any(r["dst"] == f"{M}.db.get_db" for r in view["rows"])
    assert any(r["status"] == "unresolved" for r in view["rows"])
    for r in view["rows"]:
        assert r["src"] in view["nodes"]
        if r["dst"] is not None:
            assert r["dst"] in view["nodes"]


def test_flow_view_は深さで絞れる(code_map: CodeMap) -> None:
    view = ops.flow_view(code_map, f"{M}.main.create_order", depth=1)
    assert {r["depth"] for r in view["rows"]} == {1}


def test_flow_view_で無い入口は_KeyError(code_map: CodeMap) -> None:
    with pytest.raises(KeyError):
        ops.flow_view(code_map, "nope")


def test_unreachable_は場所と手がかりを出す(code_map: CodeMap) -> None:
    page = ops.unreachable(code_map)
    assert page["total"] == 3
    assert all(u["hint"] and u["file"] for u in page["items"])


def test_roadmap_view_は段を読む順に出す(code_map: CodeMap) -> None:
    view = ops.roadmap_view(code_map)
    assert [s["order"] for s in view["steps"]] == sorted(s["order"] for s in view["steps"])
    assert view["functions"] >= view["reachable"]
    for s in view["steps"]:
        assert {"id", "title", "why", "how", "items", "omitted"} <= set(s)


def test_flow_view_は段_1_で層をまたぐ呼び出しだけを出す(code_map: CodeMap) -> None:
    view = ops.flow_view(code_map, f"{M}.main.create_order", zoom=1)
    assert view["zoom"] == 1
    assert view["rows"]
    assert all(r["dst"] is not None for r in view["rows"])
    assert view["hidden"] > 0


def test_flow_view_は外を畳んで数を出す(code_map: CodeMap) -> None:
    shut = ops.flow_view(code_map, f"{M}.main.create_order")
    opened = ops.flow_view(code_map, f"{M}.main.create_order", external=True)
    n = shut["collapsed"].get("external", 0)
    assert len(opened["rows"]) == len(shut["rows"]) + n


def test_io_view_は受け取るもの_頼るモジュール_外のライブラリを出す(code_map: CodeMap) -> None:
    v = ops.io_view(code_map, f"{M}.main.create_order")
    assert v["entry"]["id"] == f"{M}.main.create_order"
    assert [(r["kind"], r["id"]) for r in v["receives"]] == [("depends", f"{M}.db.get_db")]
    assert v["receives"][0]["node"]["file"].endswith("db.py")
    mods = [m["module"] for m in v["modules"]]
    assert mods[0] == f"{M}.main"
    assert f"{M}.services.orders" in mods
    assert all(m["functions"] >= 1 for m in v["modules"])
    assert {x["package"] for x in v["externals"]} >= {"builtins"}
    assert isinstance(v["unresolved"], int)


def test_io_view_で無い入口は_KeyError(code_map: CodeMap) -> None:
    with pytest.raises(KeyError):
        ops.io_view(code_map, "nope")


def test_roadmap_view_は_all_で上限を外す(code_map: CodeMap) -> None:
    some = ops.roadmap_view(code_map)
    full = ops.roadmap_view(code_map, all_items=True)
    for a, b in zip(some["steps"], full["steps"], strict=True):
        assert b["omitted"] == 0
        assert len(b["items"]) == len(a["items"]) + a["omitted"]


def test_features_view_はテスト・見本の機能に印を付ける(code_map: CodeMap) -> None:
    items = ops.features_view(code_map)["items"]
    assert all("aside" in f for f in items)
    assert any(not f["aside"] for f in items)
