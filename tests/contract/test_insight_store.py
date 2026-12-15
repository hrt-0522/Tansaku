"""解説の置き場の口の約束（ADR 0044）。メモリと DuckDB が同じ答えを返す。"""

from collections.abc import Callable
from pathlib import Path

import pytest

from tansaku.adapters.store.insight_duckdb import DuckDbInsightStore
from tansaku.adapters.store.memory import MemoryInsightStore
from tansaku.application.ports import InsightStore

pytestmark = pytest.mark.contract

Factory = Callable[[Path], InsightStore]


@pytest.fixture(params=["memory", "duckdb"])
def make(request: pytest.FixtureRequest) -> Factory:
    if request.param == "memory":
        mem = MemoryInsightStore()
        return lambda _p: mem
    return lambda p: DuckDbInsightStore(p / "maps.duckdb")


def test_残したものを鍵で読み戻す(make: Factory, tmp_path: Path) -> None:
    s = make(tmp_path)
    assert s.get("module", "a.b", "d1") is None
    s.put("module", "a.b", "d1", {"role": "役目", "n": [1, 2]})
    assert make(tmp_path).get("module", "a.b", "d1") == {"role": "役目", "n": [1, 2]}
    assert s.get("module", "a.b", "d2") is None
    assert s.get("overview", "a.b", "d1") is None


def test_同じ鍵は置き換える(make: Factory, tmp_path: Path) -> None:
    s = make(tmp_path)
    s.put("module", "a", "d", {"v": 1})
    s.put("module", "a", "d", {"v": 2})
    assert s.get("module", "a", "d") == {"v": 2}


def test_リポジトリごとの許可(make: Factory, tmp_path: Path) -> None:
    s = make(tmp_path)
    assert s.consent("/r") is None
    s.set_consent("/r", True)
    assert make(tmp_path).consent("/r") is True
    s.set_consent("/r", False)
    assert s.consent("/r") is False
    assert s.consent("/other") is None


def test_リポジトリを忘れると_その解説と許可だけ消える(make: Factory, tmp_path: Path) -> None:
    """Issue #190：鍵は「リポジトリ\\0名前」。ほかのリポジトリと、名前が前で重なるものは残す。"""
    s = make(tmp_path)
    s.put("module", "git:a\0m1", "d", {"v": 1})
    s.put("book", "git:a\0book", "d", {"v": 2})
    s.put("module", "git:ab\0m1", "d", {"v": 3})
    s.set_consent("git:a", True)
    s.set_consent("git:ab", True)
    s.forget_repo("git:a")
    assert s.get("module", "git:a\0m1", "d") is None
    assert s.get("book", "git:a\0book", "d") is None
    assert s.get("module", "git:ab\0m1", "d") == {"v": 3}
    assert s.consent("git:a") is None
    assert s.consent("git:ab") is True


def test_前に残したものがあるかを_指紋を問わず答える(make: Factory, tmp_path: Path) -> None:
    """書き直しか、初めて書くかを見分ける（Issue #204）。"""
    s = make(tmp_path)
    assert s.has("chapter", "r\0a") is False
    s.put("chapter", "r\0a", "old", {"v": 1})
    assert make(tmp_path).has("chapter", "r\0a") is True
    assert s.has("module", "r\0a") is False


def test_prune_は_そのリポジトリのその種類で_残す鍵以外を消す(
    make: Factory, tmp_path: Path
) -> None:
    """今の教科書に無い章の解説を消す（Issue #210）。"""
    s = make(tmp_path)
    s.put("chapter", "r\0chapter:a", "d", {"v": 1})
    s.put("chapter", "r\0chapter:old", "d", {"v": 2})
    s.put("chapter", "q\0chapter:old", "d", {"v": 3})
    s.put("book", "r\0book", "d", {"v": 4})
    assert s.prune("chapter", "r", {"r\0chapter:a"}) == 1
    assert s.has("chapter", "r\0chapter:a") and not s.has("chapter", "r\0chapter:old")
    assert s.has("chapter", "q\0chapter:old") and s.has("book", "r\0book")


def test_指紋を問わず_その鍵の最後の解説を読む(make: Factory, tmp_path: Path) -> None:
    # Issue #274：書き直しの間、渡す材料が変わって指紋が合わなくても前の解説を出す
    s = make(tmp_path)
    assert s.latest("chapter", "r\0chapter:e") is None
    s.put("chapter", "r\0chapter:e", "old", {"intro": "前"})
    assert make(tmp_path).latest("chapter", "r\0chapter:e") == {"intro": "前"}
    s.put("chapter", "r\0chapter:e", "new", {"intro": "後"})
    assert make(tmp_path).latest("chapter", "r\0chapter:e") == {"intro": "後"}
