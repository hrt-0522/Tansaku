"""手元のフォルダをワークスペースにコピーする（ADR 0041）。元は書き換えない。"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from tansaku.adapters.source.local import LocalCopySource
from tansaku.application.ports import RepoTooLarge
from tansaku.domain.intake import LocalSpec

GIT_ENV = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid",
}


def git(cwd: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", *args], cwd=cwd, env=GIT_ENV, check=True, capture_output=True, text=True
    )
    return out.stdout.strip()


def write(root: Path, rel: str, data: str | bytes) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        p.write_bytes(data)
    else:
        p.write_text(data)


@pytest.fixture
def run_git() -> Callable[..., str]:
    return git


@pytest.fixture
def put() -> Callable[[Path, str, str | bytes], None]:
    return write


Git = Callable[..., str]
Put = Callable[[Path, str, "str | bytes"], None]


@pytest.fixture
def repo(tmp_path: Path, run_git: Git, put: Put) -> Path:
    root = tmp_path / "src" / "myapp"
    root.mkdir(parents=True)
    run_git(root, "init", "-q")
    put(root, ".gitignore", "build/\n*.log\n.env\n")
    put(root, "app/main.py", "print('committed')\n")
    put(root, ".env", "TOKEN=abc\n")  # .gitignore の対象
    put(root, "build/out.py", "x = 1\n")  # .gitignore の対象
    put(root, "debug.log", "log\n")
    put(root, "config/secrets.yaml", "k: v\n")  # 追跡していても秘密は除く
    put(root, "logo.png", b"\x89PNG\0\0data")
    run_git(root, "add", "-A")
    run_git(root, "add", "-f", "config/secrets.yaml")
    run_git(root, "commit", "-q", "-m", "init")
    put(root, "app/main.py", "print('edited')\n")  # 書きかけの変更
    put(root, "app/new.py", "y = 2\n")  # 追跡していない新しいファイル
    os.symlink("/etc/passwd", root / "app" / "passwd.py")
    return root


def test_git_の決まりで選んでコピーする(tmp_path: Path, repo: Path) -> None:
    ws = LocalCopySource(tmp_path / "work").prepare(LocalSpec(str(repo)))
    files = sorted(p.relative_to(ws.root).as_posix() for p in ws.root.rglob("*") if p.is_file())
    assert files == [".gitignore", "app/main.py", "app/new.py"]
    assert (ws.root / "app/main.py").read_text() == "print('edited')\n"
    assert ws.root.name == "myapp"
    assert ws.repo == str(repo)
    o = ws.origin
    assert o.kind == "local" and o.source == str(repo) and o.ref is None
    assert o.commit is not None and len(o.commit) == 40
    assert o.excluded["secret"] == 1
    assert o.excluded["binary"] == 1
    assert o.excluded["symlink"] == 1
    assert o.excluded["ignored"] >= 3  # .env・build/・debug.log
    assert "config/secrets.yaml" in o.samples["secret"]


def test_元のフォルダは書き換えない(tmp_path: Path, repo: Path, run_git: Git) -> None:
    before = run_git(repo, "status", "--porcelain", "--ignored")
    LocalCopySource(tmp_path / "work").prepare(LocalSpec(str(repo)))
    assert run_git(repo, "status", "--porcelain", "--ignored") == before
    assert (repo / ".env").read_text() == "TOKEN=abc\n"


def test_2_回目は消したファイルが残らない(tmp_path: Path, repo: Path) -> None:
    src = LocalCopySource(tmp_path / "work")
    src.prepare(LocalSpec(str(repo)))
    (repo / "app" / "new.py").unlink()
    ws = src.prepare(LocalSpec(str(repo)))
    assert not (ws.root / "app" / "new.py").exists()
    assert (ws.root / "app" / "main.py").exists()


def test_git_でないフォルダは歩いて選ぶ(tmp_path: Path, put: Put) -> None:
    root = tmp_path / "plain"
    put(root, "a.py", "a = 1\n")
    put(root, ".env.local", "S=1\n")
    put(root, ".env.example", "S=\n")
    put(root, ".venv/lib/x.py", "x\n")
    put(root, "node_modules/m/index.js", "x\n")
    ws = LocalCopySource(tmp_path / "work").prepare(LocalSpec(str(root)))
    files = sorted(p.relative_to(ws.root).as_posix() for p in ws.root.rglob("*") if p.is_file())
    assert files == [".env.example", "a.py"]
    assert ws.origin.commit is None
    assert ws.origin.excluded["secret"] == 1
    assert ws.origin.excluded["ignored"] == 2


def test_大きすぎるファイルは除いて数える(tmp_path: Path, put: Put) -> None:
    root = tmp_path / "big"
    put(root, "a.py", "a = 1\n")
    put(root, "huge.py", "x" * 100)
    ws = LocalCopySource(tmp_path / "work", max_file_bytes=50).prepare(LocalSpec(str(root)))
    assert not (ws.root / "huge.py").exists()
    assert ws.origin.excluded["too_large"] == 1


def test_全体が上限を超えたら断る(tmp_path: Path, put: Put) -> None:
    root = tmp_path / "big"
    for i in range(5):
        put(root, f"m{i}.py", "x" * 40)
    with pytest.raises(RepoTooLarge):
        LocalCopySource(tmp_path / "work", max_repo_bytes=100).prepare(LocalSpec(str(root)))


def test_無いフォルダは_FileNotFoundError(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        LocalCopySource(tmp_path / "work").prepare(LocalSpec(str(tmp_path / "nope")))


def test_repo_の_fsmonitor_の設定は動かさない(tmp_path: Path, repo: Path, run_git: Git) -> None:
    marker = tmp_path / "pwned"
    run_git(repo, "config", "core.fsmonitor", f"touch {marker}; false")
    LocalCopySource(tmp_path / "work").prepare(LocalSpec(str(repo)))
    assert not marker.exists()


def test_作業ツリーで消した追跡ファイルは入れず数えもしない(tmp_path: Path, repo: Path) -> None:
    (repo / ".gitignore").unlink()
    ws = LocalCopySource(tmp_path / "work").prepare(LocalSpec(str(repo)))
    assert not (ws.root / ".gitignore").exists()
    assert all(".gitignore" not in v for v in ws.origin.samples.values())


def test_全体の上限で使用中と無関係なフォルダを消さない(tmp_path: Path) -> None:
    base = tmp_path / "work"
    src = tmp_path / "src"
    src.mkdir()
    path = src / "main.py"
    path.write_text("x = 1\n")
    other = base / "other"
    other.mkdir(parents=True)
    (other / "mine").write_text("keep")
    adapter = LocalCopySource(base, max_total_bytes=12)
    first = adapter.prepare(LocalSpec(str(src)))
    path.write_text("x = 2\n")
    with pytest.raises(RepoTooLarge):
        adapter.prepare(LocalSpec(str(src)))
    assert (first.root / "main.py").read_text() == "x = 1\n"
    assert (other / "mine").read_text() == "keep"
    assert path.read_text() == "x = 2\n"
    del first
    next_ws = adapter.prepare(LocalSpec(str(src)))
    assert (next_ws.root / "main.py").read_text() == "x = 2\n"
