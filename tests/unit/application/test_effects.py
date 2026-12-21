from pathlib import Path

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
