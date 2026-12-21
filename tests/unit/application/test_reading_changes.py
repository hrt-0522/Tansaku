import pytest

from tansaku.application.usecases import reading_changes as changes
from tansaku.domain.map import CodeMap, Node, NodeKind
from tansaku.domain.readings import Reading, Readings

MAP = CodeMap([Node("f", NodeKind.FUNCTION, "price", "a.py", 1, 2)])
NOW = Reading(None, "new", {"a.py": "2", "same.py": "3", "setup.cfg": "4"})
PAIR = Readings("repo", NOW, Reading(None, "old", {"a.py": "1", "same.py": "3", "gone.py": "5"}))


def test_summary() -> None:
    assert changes.summary(None, MAP)["current"] is None
    assert changes.summary(Readings("repo", NOW), MAP)["previous"] is None
    assert changes.summary(Readings("repo", NOW, NOW), MAP)["items"] == []
    assert changes.summary(PAIR, MAP)["items"] == [
        {"file": "a.py", "kind": "modified", "readable": True},
        {"file": "gone.py", "kind": "deleted", "readable": False},
        {"file": "setup.cfg", "kind": "added", "readable": False},
    ]


@pytest.mark.parametrize("file", ["same.py", "gone.py", "setup.cfg", "../a.py"])
def test_reject_before_read(file: str) -> None:
    with pytest.raises(ValueError):
        changes.material(PAIR, MAP, file, lambda _: pytest.fail("read"))


def test_bound_and_evidence() -> None:
    evidence = changes.material(
        PAIR, MAP, "a.py", lambda _: "def price():\n    return 3\n" + "x\n" * 300 + "SECRET"
    )
    assert "SECRET" not in evidence.prompt
    assert len(evidence.prompt) <= 2000
    reply = {"behavior": "3 を返す", "impact": "合計に影響しそう", "line": 2, "quote": "return 3"}
    assert evidence.verify(reply)["function"] == "price"
    invalid: list[dict[str, object]] = [
        {"behavior": "以前は 1 を返していたが、今は 3 を返す"},
        {"impact": "変更前は例外だった"},
        {"line": 201},
        {"line": True},
        {"quote": "return 4"},
        {"quote": ""},
    ]
    for bad in invalid:
        with pytest.raises(ValueError):
            evidence.verify({**reply, **bad})
