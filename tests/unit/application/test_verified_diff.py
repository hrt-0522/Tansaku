import pytest

from tansaku.application.usecases import verified_diff


def test_long_and_swapped_evidence() -> None:
    prefix = "x = 0\n" * 3500
    diff = verified_diff.build("a.py", prefix + "return 1", prefix + "return 2")
    assert len(diff.prompt) <= 2000
    assert "3501" in diff.prompt and "return 1" in diff.prompt
    before = {"line": 3501, "quote": "return 1"}
    after = {"line": 3501, "quote": "return 2"}
    reply = {"change": "戻り値が変わる", "impact": "", "before": before, "after": after}
    assert diff.verify(reply)["after"] == after
    for bad in [
        after,
        {"line": 1, "quote": "x = 0"},
        {"line": 3501, "quote": "return"},
        {"line": True, "quote": "return 1"},
    ]:
        with pytest.raises(ValueError):
            diff.verify({**reply, "before": bad})


@pytest.mark.parametrize("deleted", [True, False])
def test_one_side(deleted: bool) -> None:
    code = "return 1"
    diff = verified_diff.build("a.py", code if deleted else None, None if deleted else code)
    proof = {"line": 1, "quote": code}
    missing = {"line": 0, "quote": ""}
    reply = {
        "change": "処理",
        "impact": "",
        "before": proof if deleted else missing,
        "after": missing if deleted else proof,
    }
    assert diff.verify(reply)["change"] == "処理"
    with pytest.raises(ValueError):
        diff.verify({**reply, "before": proof, "after": proof})


def test_consent_scope() -> None:
    diff = verified_diff.build("a.py", "x=1", "x=2")
    assert diff.token("claude", "map", "v1", "v2") != diff.token("claude", "map", "v2", "v3")
    assert diff.token("claude", "map", "v1", "v2") != diff.token("codex", "map", "v1", "v2")
