"""同じ名前で定義し直した関数（Issue #73）：点の id が重ならず、どの定義も落とさない。"""

from pathlib import Path

from tansaku.domain.map import CodeMap, EdgeKind, EdgeStatus, check_map
from tansaku.entrypoints.composition import index
from tansaku.languages.python.coverage import unreachable_functions

ROOT = Path(__file__).parents[2] / "fixtures" / "redefined"
M = "redef_app.main"


def _map() -> CodeMap:
    return index(ROOT)


def test_定義し直しても地図の決まりを守る() -> None:
    assert check_map(_map()) == []


def test_どの定義も点になり_2_つ目からは行で区別する() -> None:
    ids = {n.id for n in _map().nodes}
    assert {f"{M}.helper", f"{M}.helper@L5"} <= ids
    assert {f"{M}.make.inner", f"{M}.make.inner@L21"} <= ids


def test_最初の定義から定義し直しへのつながりを残す() -> None:
    edges = [
        (e.src, e.dst, e.reason)
        for e in _map().edges
        if e.kind is EdgeKind.DEPENDS and e.status is EdgeStatus.RESOLVED
    ]
    assert (f"{M}.helper", f"{M}.helper@L5", "redefinition") in edges
    assert (f"{M}.make.inner", f"{M}.make.inner@L21", "redefinition") in edges


def test_定義し直しの中の呼び出しも結ぶ() -> None:
    dsts = {e.dst for e in _map().edges if e.src == f"{M}.helper@L5" and e.kind is EdgeKind.CALLS}
    assert f"{M}.used_by_second" in dsts


def test_定義し直しも入口から届く() -> None:
    unreached = {u.node_id for u in unreachable_functions(_map())}
    assert not unreached & {f"{M}.helper@L5", f"{M}.make.inner@L21", f"{M}.used_by_second"}
