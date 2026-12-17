"""地図を使い回す：同じ中身なら作り直さず、変えたら作り直す（ADR 0026）。"""

import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from tansaku.adapters.parsing.treesitter_python import TreeSitterParser
from tansaku.adapters.source.local import LocalSnapshot
from tansaku.adapters.store.memory import MemoryGraphStore
from tansaku.application.usecases.indexing import SCHEMA_VERSION, index_cached, map_key
from tansaku.domain.map import CodeMap

SAMPLE = Path(__file__).parents[2] / "fixtures" / "sample_repo"


class CountingParser(TreeSitterParser):
    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    def parse(self, root: Path):  # type: ignore[no-untyped-def]
        self.calls += 1
        return super().parse(root)


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    dst = tmp_path / "repo"
    shutil.copytree(SAMPLE, dst)
    return dst


def run(repo: Path, store: MemoryGraphStore, parser: CountingParser) -> CodeMap:
    return index_cached(repo, parser, [], store, LocalSnapshot())


def test_同じ中身なら作り直さない(repo: Path) -> None:
    store, parser = MemoryGraphStore(), CountingParser()
    first = run(repo, store, parser)
    second = run(repo, store, parser)
    assert parser.calls == 1
    assert set(first.nodes) == set(second.nodes)


def test_中身を変えたら作り直す(repo: Path) -> None:
    store, parser = MemoryGraphStore(), CountingParser()
    run(repo, store, parser)
    (repo / "sample_app" / "util.py").write_text("def changed():\n    return 1\n")
    m = run(repo, store, parser)
    assert parser.calls == 2
    assert "sample_app.util.changed" in {n.id for n in m.nodes}


def test_ファイルを足したら作り直す(repo: Path) -> None:
    store, parser = MemoryGraphStore(), CountingParser()
    run(repo, store, parser)
    (repo / "sample_app" / "extra.py").write_text("def e():\n    return 2\n")
    run(repo, store, parser)
    assert parser.calls == 2


def test_読まないフォルダの変化では作り直さない(repo: Path) -> None:
    store, parser = MemoryGraphStore(), CountingParser()
    run(repo, store, parser)
    (repo / ".venv").mkdir()
    (repo / ".venv" / "x.py").write_text("x = 1\n")
    (repo / "notes.txt").write_text("memo\n")
    run(repo, store, parser)
    assert parser.calls == 1


def test_指紋は場所に寄らず中身で決まる(repo: Path, tmp_path: Path) -> None:
    other = tmp_path / "other"
    shutil.copytree(repo, other)
    snap = LocalSnapshot()
    assert snap.fingerprint(repo) == snap.fingerprint(other)
    assert len(snap.fingerprint(repo)) == 64


def test_版4の地図を残して版5で作り直す(repo: Path) -> None:
    store, parser = MemoryGraphStore(), CountingParser()
    key = map_key(repo, [], LocalSnapshot())
    assert key.schema_version == SCHEMA_VERSION == 5
    old = replace(key, schema_version=4)
    store.save(old, CodeMap())
    graph = run(repo, store, parser)
    assert parser.calls == 1 and graph.nodes
    assert store.load(old) == CodeMap()
    assert store.load(key) == graph
