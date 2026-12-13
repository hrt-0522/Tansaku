"""ガイドの段で見せる事実：フォルダの木・モジュールの札・ソースの行。"""

from pathlib import Path

import pytest

from tansaku.application.usecases import guide
from tansaku.domain.map import CodeMap
from tansaku.entrypoints.composition import index

SAMPLE = Path(__file__).parents[2] / "fixtures" / "sample_repo"
M = "sample_app"


@pytest.fixture(scope="module")
def code_map() -> CodeMap:
    return index(SAMPLE)


class FakeFiles:
    def __init__(self, files: dict[str, str]) -> None:
        self.files = files

    def read_text(self, root: Path, rel: str) -> str:
        return self.files[rel]


def test_tree_はフォルダごとにファイルと関数を数える(code_map: CodeMap) -> None:
    folders = {f["path"]: f for f in guide.tree(code_map)}
    top = folders["sample_app/"]
    assert top["depth"] == 0
    assert top["files"] == 5  # __init__・cli・db・main・util
    assert folders["sample_app/services/"]["depth"] == 1
    assert folders["sample_app/services/"]["functions"] >= 1
    assert top["all_functions"] == sum(
        f["functions"] for p, f in folders.items() if p.startswith("sample_app/")
    )
    assert all("layer" in f for f in folders.values())


def test_module_card_は定義と_呼ぶ先と呼ぶ元を出す(code_map: CodeMap) -> None:
    card = guide.module_card(code_map, f"{M}.services.orders")
    assert card["file"] == "sample_app/services/orders.py"
    names = [d["name"] for d in card["defs"]]
    assert "OrderService" in names
    assert any(u["module"] == f"{M}.main" for u in card["used_by"])
    assert card["layer"]


def test_module_card_で無いモジュールは_KeyError(code_map: CodeMap) -> None:
    with pytest.raises(KeyError):
        guide.module_card(code_map, "nope")


def test_source_lines_は地図のファイルの行を返す(code_map: CodeMap) -> None:
    files = FakeFiles({"sample_app/util.py": "a\nb\nc\nd\n"})
    got = guide.source_lines(code_map, Path("/r"), files, "sample_app/util.py", start=2, end=3)
    assert got == {
        "file": "sample_app/util.py",
        "start": 2,
        "end": 3,
        "total": 4,
        "lines": ["b", "c"],
    }


def test_source_lines_は行の範囲を丸め_上限で切る(code_map: CodeMap) -> None:
    text = "\n".join(str(i) for i in range(1, guide.MAX_LINES + 501))
    files = FakeFiles({"sample_app/util.py": text})
    got = guide.source_lines(code_map, Path("/r"), files, "sample_app/util.py", start=-5)
    assert got["start"] == 1
    assert got["end"] == guide.MAX_LINES
    assert len(got["lines"]) == guide.MAX_LINES


def test_source_lines_は地図に無いファイルを読まない(code_map: CodeMap) -> None:
    files = FakeFiles({"../secret": "x"})
    with pytest.raises(guide.NotInMap):
        guide.source_lines(code_map, Path("/r"), files, "../secret")


GROUPS = {
    "全体": ["sample_app/"],
    "受け口": ["sample_app/routers/"],
    "処理": ["sample_app/services/"],
}


def test_reflexion_は推測の矢印を実際の依存と比べる(code_map: CodeMap) -> None:
    got = guide.reflexion(
        code_map, GROUPS, [("受け口", "処理"), ("処理", "全体"), ("処理", "受け口")]
    )
    pairs = {(m["src"], m["dst"]) for m in got["matches"]}
    assert ("受け口", "処理") in pairs
    assert ("処理", "全体") in pairs
    assert {(a["src"], a["dst"]) for a in got["absences"]} == {("処理", "受け口")}
    div = {(d["src"], d["dst"]): d for d in got["divergences"]}
    assert ("全体", "処理") in div  # main.py が OrderService を使う
    ex = div[("全体", "処理")]["examples"][0]
    assert ex["file"].startswith("sample_app/") and ex["line"] > 0
    assert all(m["edges"] > 0 for m in got["matches"])


def test_reflexion_はどのまとまりにも入らないモジュールを数える(code_map: CodeMap) -> None:
    got = guide.reflexion(code_map, {"受け口": ["sample_app/routers/"]}, [])
    assert got["unassigned_modules"] > 0


def test_reflexion_は知らないまとまりの矢印を断る(code_map: CodeMap) -> None:
    with pytest.raises(ValueError):
        guide.reflexion(code_map, GROUPS, [("受け口", "無い")])
