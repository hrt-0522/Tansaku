"""解析成功時の二版を再起動後にも比較できる（#346）。"""

import hashlib
import subprocess
from contextlib import closing
from pathlib import Path

import pytest

from tansaku.adapters.parsing.treesitter_python import TreeSitterParser
from tansaku.adapters.store.duckdb_store import DuckDbGraphStore
from tansaku.domain.intake import LocalSpec
from tansaku.entrypoints import composition as app


def publish(data: Path, src: Path, name: str = "a") -> None:
    ws = app.open_source(LocalSpec(str(src)), app.workspaces_dir(data))
    app.index_and_remember(ws, data, name, lambda _: {})


def test_二版と差分と再読込と削除(tmp_path: Path) -> None:
    data, src = tmp_path / "data", tmp_path / "src"
    src.mkdir()
    for name in ("old.py", "same.py", "edit.py", "ignored.txt"):
        (src / name).write_text("x = 1")
    publish(data, src)
    db = data / "maps.duckdb"
    with closing(DuckDbGraphStore(db)) as store:
        first = store.readings("a")
        assert first and first.previous is None and first.changes() is None
        assert first.current.commit is None
        record = store.record("a")
        assert record and first.current.fingerprint == record.key.commit
        assert first.current.files["edit.py"] == hashlib.sha256(b"x = 1").hexdigest()

    (src / "old.py").unlink()
    (src / "edit.py").write_text("x = 2")
    (src / "new.py").write_text("pass")
    publish(data, src)
    (src / "ignored.txt").write_text("other")
    publish(data, src)
    with closing(DuckDbGraphStore(db)) as store:
        pair = store.readings("a")
        assert pair and pair.previous == first.current
        assert pair.changes() == {
            "new.py": "added",
            "old.py": "deleted",
            "same.py": "unchanged",
            "edit.py": "modified",
        }
    (src / "edit.py").write_text("x = 3")
    publish(data, src)
    with closing(DuckDbGraphStore(db)) as store:
        third = store.readings("a")
        assert third and third.previous == pair.current
        store.forget("a")
        assert store.readings("a") is None


def test_未コミットと解析失敗(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data, src = tmp_path / "data", tmp_path / "src"
    src.mkdir()

    def git(*args: str) -> str:
        return subprocess.check_output(["git", *args], cwd=src, text=True).strip()

    git("init", "-q")
    path = src / "main.py"
    path.write_text("pass")
    git("add", "main.py")
    git("-c", "user.name=test", "-c", "user.email=test@example.com", "commit", "-qm", "init")
    publish(data, src)
    path.write_text("x = 2")

    def fail(*args: object) -> None:
        raise ValueError("parse")

    with monkeypatch.context() as patch:
        patch.setattr(TreeSitterParser, "parse", fail)
        with pytest.raises(ValueError, match="parse"):
            publish(data, src)
    path.write_text("x = 3")
    publish(data, src)
    with closing(DuckDbGraphStore(data / "maps.duckdb")) as store:
        pair = store.readings("a")
        assert pair and pair.previous
        assert pair.previous.commit == pair.current.commit == git("rev-parse", "HEAD")
        assert pair.previous.files == {"main.py": hashlib.sha256(b"pass").hexdigest()}
        assert pair.current.fingerprint != pair.previous.fingerprint
        assert pair.changes() == {"main.py": "modified"}

    git("add", "main.py")
    git("-c", "user.name=test", "-c", "user.email=test@example.com", "commit", "-qm", "save")
    publish(data, src)
    with closing(DuckDbGraphStore(data / "maps.duckdb")) as store:
        clean = store.readings("a")
        assert clean and clean.previous == pair.current
        assert clean.current.commit == git("rev-parse", "HEAD") != pair.current.commit
        assert clean.changes() == {"main.py": "unchanged"}


def test_旧DBと別リポジトリ(tmp_path: Path) -> None:
    data = tmp_path / "data"
    db = data / "maps.duckdb"
    for src in (tmp_path / "one", tmp_path / "two"):
        src.mkdir()
        (src / "a.py").write_text("pass")
        publish(data, src)
        with closing(DuckDbGraphStore(db)) as store:
            pair = store.readings("a")
            assert pair and pair.previous is None
    with closing(DuckDbGraphStore(db)) as store:
        store.con.execute("DROP TABLE readings")
    with closing(DuckDbGraphStore(db)) as store:
        assert store.record("a") and store.readings("a") is None
    publish(data, src)
    with closing(DuckDbGraphStore(db)) as store:
        pair = store.readings("a")
        assert pair and pair.previous is None


def test_保存途中の失敗で地図も二版も戻す(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data, src = tmp_path / "data", tmp_path / "src"
    src.mkdir()
    path = src / "a.py"
    path.write_text("pass")
    publish(data, src)
    db = data / "maps.duckdb"
    with closing(DuckDbGraphStore(db)) as store:
        record, pair = store.record("a"), store.readings("a")

    def fail(*args: object) -> None:
        raise RuntimeError("save")

    path.write_text("x = 1")
    monkeypatch.setattr(DuckDbGraphStore, "_write_reading", fail)
    with pytest.raises(RuntimeError, match="save"):
        publish(data, src)
    with closing(DuckDbGraphStore(db)) as store:
        assert store.record("a") == record
        assert store.readings("a") == pair


@pytest.mark.parametrize(("edit", "other"), [("lib.ts", "view.tsx"), ("view.tsx", "lib.ts")])
def test_TSとTSXだけの変更を比較し再読込でも前版を保つ(
    tmp_path: Path, edit: str, other: str
) -> None:
    data, src = tmp_path / "data", tmp_path / "src"
    src.mkdir()
    sources = {
        "lib.py": "def run(): pass",
        "lib.ts": "export function run() { return 1 }",
        "view.tsx": "export function View() { return <div/> }",
    }
    for path, text in sources.items():
        (src / path).write_text(text)
    publish(data, src)
    db = data / "maps.duckdb"
    with closing(DuckDbGraphStore(db)) as store:
        first = store.readings("a")
        assert first and first.changes() is None
        assert first.current.files == {
            path: hashlib.sha256(text.encode()).hexdigest() for path, text in sources.items()
        }
        record = store.record("a")
        assert record
        graph = store.load(record.key)
        assert graph and {n.path for n in graph.nodes} == set(sources)

    changed = sources[edit] + "\n// 更新"
    (src / edit).write_text(changed)
    publish(data, src)
    (src / "types.d.ts").write_text("declare function run(): void;")
    publish(data, src)
    with closing(DuckDbGraphStore(db)) as store:
        pair = store.readings("a")
        assert pair and pair.previous == first.current
        assert pair.current.fingerprint != first.current.fingerprint
        assert pair.current.files[edit] == hashlib.sha256(changed.encode()).hexdigest()
        assert pair.changes() == {edit: "modified", other: "unchanged", "lib.py": "unchanged"}

    (src / edit).rename(src / ("new" + Path(edit).suffix))
    publish(data, src)
    with closing(DuckDbGraphStore(db)) as store:
        moved = store.readings("a")
        assert moved and moved.previous == pair.current
        assert moved.changes() == {
            edit: "deleted",
            "new" + Path(edit).suffix: "added",
            other: "unchanged",
            "lib.py": "unchanged",
        }
