"""地図を使い回す：同じ中身なら作り直さず、変えたら作り直す（ADR 0026）。"""

import shutil
from pathlib import Path

import pytest

from code_reading_assistant.adapters.parsing.treesitter_python import TreeSitterParser
from code_reading_assistant.adapters.source.local import LocalSnapshot
from code_reading_assistant.adapters.store.memory import MemoryGraphStore
from code_reading_assistant.application.usecases.indexing import SCHEMA_VERSION, index_cached
from code_reading_assistant.domain.map import CodeMap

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


def test_形の版は1() -> None:
    assert SCHEMA_VERSION == 1
