from pathlib import Path
from typing import Any

from tansaku.application.usecases import effects
from tansaku.entrypoints.composition import index


def test_実装を明示した断定だけを問題にする(tmp_path: Path) -> None:
    source = """
def archive(x):
    return x

def store(x):
    x.write_text("ok")

def persist(x):
    return other(x)

def save(x):
    return x
"""
    (tmp_path / "work.py").write_text(source)
    graph = index(tmp_path)
    owners = {n.id: "work" for n in graph.nodes}
    facts = effects.Evidence(graph, owners, lambda _: source).for_module("work")
    assert effects.conflict("`archive` が結果を保存する。", facts)
    for text in (
        "`archive` は保存しない。",
        "`archive` が保存するとは限りません。",
        "`archive` が保存するかは不明です。",
        "`archive` が保存していません。",
        "`store` が保存します。",
        "`persist` が保存を委譲する。",
        "`other` が保存する。",
        "結果を保存します。",
    ):
        assert effects.conflict(text, facts) is None, text


def test_クラスごとの呼び先を混ぜない(tmp_path: Path) -> None:
    source = """
def save(x):
    return x

def store(x):
    x.write_text("ok")

class Sender:
    def handle(self, x):
        return save(x)

class Writer:
    def handle(self, x):
        return store(x)

class Mixed:
    def accept(self, x):
        return save(x)

    def record(self, x):
        return store(x)
"""
    (tmp_path / "work.py").write_text(source)
    graph = index(tmp_path)
    owners = {n.id: "work" for n in graph.nodes}
    facts = effects.Evidence(graph, owners, lambda _: source).for_module("work")
    assert effects.conflict("`Sender` は保存します。", facts)
    assert effects.conflict("`Mixed` の accept が保存します。", facts)
    for subject in ("Writer", "Mixed", "Mixed.record", "Unrelated"):
        assert not effects.conflict(f"`{subject}` は保存します。", facts)


def test_章が明示した名前と否定を同じ機能の要約に結びつける(tmp_path: Path) -> None:
    (tmp_path / "work.py").write_text("def archive(x):\n    return x\n")
    graph = index(tmp_path)
    evidence = effects.Evidence(
        graph, {n.id: "work" for n in graph.nodes}, lambda p: (tmp_path / p).read_text()
    )
    review = effects.Consistency(evidence)
    review.chapter("one", {"work.archive"}, {"flow": "`archive` は保存しません。"})
    review.chapter("two", {"work.archive"}, {"flow": "入力を返します。"})
    overview = {
        "overview": {},
        "features": {k: {"summary": "記録を保存します。"} for k in ("one", "two")},
    }
    assert review.overview(overview)
    assert "保存します" not in overview["features"]["one"]["summary"]
    assert overview["features"]["two"]["summary"] == "記録を保存します。"


def test_保存前の処理を残すのは実装と矛盾する断定だけ(tmp_path: Path) -> None:
    source = """
def save(x):
    return x

def store(x):
    x.write_text("ok")
"""
    (tmp_path / "work.py").write_text(source)
    graph = index(tmp_path)
    review = effects.Consistency(
        effects.Evidence(graph, {n.id: "work" for n in graph.nodes}, lambda _: source)
    )
    review.chapter("one", {"work.save"}, {})
    review.chapter("two", {"work.store"}, {})
    for text, expected in (
        ("検査を行ってから保存します。", "検査を行います。"),
        ("入力の確認を行い、最後に永続化する。", "入力の確認を行う。"),
        ("値を検証し、保存します。", "値を検証します。"),
        ("入力を確認した後に保存する。", "入力を確認する。"),
        ("内容を検査してから、DBに保存します。", "内容を検査します。"),
        ("内容を検査してから保存しません。", "内容を検査してから保存しません。"),
        (
            "内容を検査してから保存するとは限りません。",
            "内容を検査してから保存するとは限りません。",
        ),
    ):
        payload = {"overview": {}, "features": {k: {"summary": text} for k in ("one", "two")}}
        review.overview(payload)
        assert payload["features"]["one"]["summary"] == expected
        assert payload["features"]["two"]["summary"] == text


def test_明示した呼び先の先だけを照合し他の文の範囲は広げない(tmp_path: Path) -> None:
    source = """
def start(x):
    return place(x)

def place(x):
    return save(x)

def save(x):
    return x
"""
    (tmp_path / "work.py").write_text(source)
    graph = index(tmp_path)
    evidence = effects.Evidence(graph, {n.id: "work" for n in graph.nodes}, lambda _: source)
    facts = evidence.for_steps({"work.start"})
    assert effects.conflict("`place` が保存します。", facts) == (
        "work.save：引数か定数を返すだけ。保存すると断定せず、実装から分かることを書いてください。"
    )
    assert effects.conflict("保存します。", facts) is None
    check = effects.Consistency(evidence)
    assert not check.chapter("feature", {"work.start"}, {"intro": "`place` は保存しません。"})
    check.chapter("other", {"work.start"}, {})
    overview: dict[str, Any] = {
        "features": {
            "feature": {"summary": "注文です。保存します。"},
            "other": {"summary": "保存します。"},
        },
        "overview": {"purpose": "`place` が保存します。"},
    }
    assert check.overview(overview)
    assert overview["features"]["feature"]["summary"] == "注文です。"
    assert overview["features"]["other"]["summary"] == "保存します。"
    assert overview["overview"]["purpose"] == "この処理は引数か定数を返すだけです。"
