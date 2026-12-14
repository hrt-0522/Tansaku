"""解説の置き場（DuckDB）が、読むたびにファイルを開き直さないこと（Issue #218）。"""

from pathlib import Path

import duckdb
import pytest

from tansaku.adapters.store import duckdb_store, insight_duckdb
from tansaku.adapters.store.insight_duckdb import DuckDbInsightStore


@pytest.fixture
def opens(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []
    real = duckdb_store._connect

    def counting(path: str, wait: float) -> duckdb.DuckDBPyConnection:
        seen.append(path)
        return real(path, wait)

    monkeypatch.setattr(insight_duckdb, "_connect", counting)
    return seen


def test_続けて読むときはファイルを開き直さない(tmp_path: Path, opens: list[str]) -> None:
    s = DuckDbInsightStore(tmp_path / "maps.duckdb")
    s.put("chapter", "r\0chapter:a", "d", {"intro": "a"})
    s.set_consent("r", True)
    assert s.get("chapter", "r\0chapter:a", "d") == {"intro": "a"}
    opens.clear()
    for _ in range(5):
        assert s.get("chapter", "r\0chapter:a", "d") == {"intro": "a"}
        assert s.get("chapter", "r\0chapter:b", "d") is None
        assert s.consent("r") is True
        assert s.has("chapter", "r\0chapter:a")
    assert opens == []


def test_返した中身を書き換えても_置き場は変わらない(tmp_path: Path) -> None:
    s = DuckDbInsightStore(tmp_path / "maps.duckdb")
    s.put("chapter", "k", "d", {"steps": [1]})
    got = s.get("chapter", "k", "d")
    assert got is not None
    got["steps"].append(2)
    assert s.get("chapter", "k", "d") == {"steps": [1]}


def test_ほかの置き場_ほかのプロセス_が書いたものも読める(tmp_path: Path) -> None:
    s = DuckDbInsightStore(tmp_path / "maps.duckdb")
    assert s.get("chapter", "k", "d") is None
    assert s.consent("r") is None
    other = DuckDbInsightStore(tmp_path / "maps.duckdb")
    other.put("chapter", "k", "d", {"v": 1})
    other.set_consent("r", False)
    assert s.get("chapter", "k", "d") == {"v": 1}
    assert s.consent("r") is False
    other.forget_repo("r")
    assert s.consent("r") is None
