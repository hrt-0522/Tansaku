"""Git の URL から取り込む（ADR 0020・0041）。テストは file:// の手元のリポジトリで本物の git を使う。"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from tansaku.adapters.source.git import GitRemoteSource, git_env
from tansaku.application.ports import FetchFailed, GitAuthFailed
from tansaku.domain.intake import GitSpec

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
def upstream(tmp_path: Path, run_git: Git, put: Put) -> Path:
    root = tmp_path / "upstream" / "demo"
    root.mkdir(parents=True)
    run_git(root, "init", "-q", "-b", "main")
    put(root, "app/main.py", "print('v1')\n")
    put(root, ".env", "TOKEN=committed-by-mistake\n")
    put(root, "logo.png", b"\x89PNG\0\0")
    os.symlink("/etc/passwd", root / "passwd.py")
    put(root, ".gitattributes", "*.py filter=evil\n")
    hooks = root / ".githooks"
    put(root, ".githooks/post-checkout", f"#!/bin/sh\ntouch {tmp_path}/hooked\n")
    (hooks / "post-checkout").chmod(0o755)
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", "v1")
    run_git(root, "tag", "v1")
    put(root, "app/main.py", "print('v2')\n")
    run_git(root, "commit", "-q", "-am", "v2")
    run_git(root, "checkout", "-q", "-b", "feature")
    put(root, "app/feature.py", "f = 1\n")
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", "feature")
    run_git(root, "checkout", "-q", "main")
    return root


def spec(upstream: Path, ref: str | None = None) -> GitSpec:
    return GitSpec(url=upstream.as_uri(), host="", key="local/demo", name="demo", ref=ref)


def source(tmp_path: Path, **kw: object) -> GitRemoteSource:
    return GitRemoteSource(tmp_path / "work", protocols=("file",), **kw)  # type: ignore[arg-type]


def files(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


def test_既定のブランチを浅く取り込む(tmp_path: Path, upstream: Path, run_git: Git) -> None:
    ws = source(tmp_path).prepare(spec(upstream))
    assert files(ws.root) == [".gitattributes", ".githooks/post-checkout", "app/main.py"]
    assert (ws.root / "app/main.py").read_text() == "print('v2')\n"
    assert ws.root.name == "demo"
    assert ws.repo == "git:local/demo"
    o = ws.origin
    assert o.kind == "git" and o.ref is None
    assert o.commit == run_git(upstream, "rev-parse", "main")
    assert o.excluded["secret"] == 1 and o.excluded["binary"] == 1 and o.excluded["symlink"] == 1
    assert not (tmp_path / "hooked").exists()


def test_タグとブランチとコミットを選べる(tmp_path: Path, upstream: Path, run_git: Git) -> None:
    src = source(tmp_path)
    v1 = src.prepare(spec(upstream, "v1"))
    assert (v1.root / "app/main.py").read_text() == "print('v1')\n"
    feat = src.prepare(spec(upstream, "feature"))
    assert (feat.root / "app/feature.py").exists()
    sha = run_git(upstream, "rev-parse", "v1")
    by_sha = src.prepare(spec(upstream, sha))
    assert by_sha.origin.commit == sha
    # ref ごとにワークスペースが分かれる
    assert v1.root != feat.root


def test_2_回目は_fetch_で新しくなる(
    tmp_path: Path, upstream: Path, run_git: Git, put: Put
) -> None:
    src = source(tmp_path)
    src.prepare(spec(upstream))
    put(upstream, "app/main.py", "print('v3')\n")
    run_git(upstream, "commit", "-q", "-am", "v3")
    ws = src.prepare(spec(upstream))
    assert (ws.root / "app/main.py").read_text() == "print('v3')\n"


def test_無い_ref_は_FetchFailed(tmp_path: Path, upstream: Path) -> None:
    with pytest.raises(FetchFailed):
        source(tmp_path).prepare(spec(upstream, "no-such-branch"))


def test_許していない仕組みの_URL_は_git_も断る(tmp_path: Path, upstream: Path) -> None:
    with pytest.raises(FetchFailed):
        GitRemoteSource(tmp_path / "work").prepare(spec(upstream))


def test_鍵は子のプロセスの環境だけに入る() -> None:
    env = git_env(token="ghp_example_token_value", host="github.com")
    joined = " ".join(f"{k}={v}" for k, v in env.items())
    assert "ghp_example_token_value" not in joined  # base64 で入る
    keys = {env[k] for k in env if k.startswith("GIT_CONFIG_KEY_")}
    assert "http.https://github.com/.extraheader" in keys
    assert env["GIT_TERMINAL_PROMPT"] == "0"
    assert env["GIT_CONFIG_NOSYSTEM"] == "1"


def test_鍵が無ければ_extraheader_は入らない() -> None:
    env = git_env(token=None, host="github.com")
    assert not any(v == "http.https://github.com/.extraheader" for v in env.values())


def test_鍵は_ワークスペースにも_git_の設定にも残らない(tmp_path: Path, upstream: Path) -> None:
    src = source(tmp_path, token_for=lambda host: "secret-token-1234567890")
    src.prepare(spec(upstream))
    for p in (tmp_path / "work").rglob("*"):
        if p.is_file():
            data = p.read_bytes()
            assert b"secret-token-1234567890" not in data
            assert b"c2VjcmV0LXRva2Vu" not in data  # base64 の頭


def test_誤りの文は鍵を伏せて最初の_fatal_を出す() -> None:
    from tansaku.adapters.source.git import _classify

    err = _classify("remote: x\nfatal: unable to access 'https://user:tok@h/a/': timed out\nmore\n")
    assert "tok" not in str(err) and "timed out" in str(err)
    ssh = _classify(
        "git@github.com: Permission denied (publickey).\nfatal: Could not read from remote repository.\n\nPlease make sure you have the correct access rights\n"
    )
    assert isinstance(ssh, GitAuthFailed)


def test_同じrefの取得で前の本文を上書きしない(tmp_path: Path, upstream: Path) -> None:
    src = source(tmp_path)
    before = src.prepare(spec(upstream, "main"))
    write(upstream, "app/main.py", "print('next')\n")
    git(upstream, "commit", "-qam", "next")
    after = src.prepare(spec(upstream, "main"))
    assert (after.root / "app/main.py").read_text() == "print('next')\n"
    assert (before.root / "app/main.py").read_text() == "print('v2')\n"


def test_同じrefで保存に失敗した後も前のコミットと本文を開く(
    tmp_path: Path, upstream: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    import tansaku.entrypoints.server.app as server
    from tansaku.adapters.secrets.memory import MemoryCredentialStore
    from tansaku.application.ports import StoreBusy

    data = tmp_path / "data"
    remote = GitRemoteSource(data / "workspaces", protocols=("file",))
    body = {"source": "https://example.invalid/demo", "ref": "main"}
    monkeypatch.setattr(server, "classify_source", lambda *_: spec(upstream, "main"))

    def client() -> TestClient:
        return TestClient(
            server.create_app(data, credentials=MemoryCredentialStore(), remote=remote)
        )

    c = client()
    first = c.post("/api/maps", json=body).json()
    base = "/api/maps/" + first["id"]
    write(upstream, "app/main.py", "print('next')\n")
    git(upstream, "commit", "-qam", "next")

    def busy(*args: object) -> None:
        raise StoreBusy("busy")

    with monkeypatch.context() as patch:
        patch.setattr(server, "index_and_remember", busy)
        assert c.post("/api/maps", json=body).status_code == 503
    for reader in (c, client()):
        assert reader.get(base).json() == first
        res = reader.get(f"{base}/source", params={"file": "app/main.py"})
        assert res.json()["lines"] == ["print('v2')"]
    updated = c.post("/api/maps", json=body).json()
    assert updated["id"] == first["id"]
    assert updated["origin"]["commit"] == git(upstream, "rev-parse", "HEAD")
    assert client().get(f"{base}/source", params={"file": "app/main.py"}).json()["lines"] == [
        "print('next')"
    ]


def test_全体の上限を超えた取得で新しいcloneを残さない(tmp_path: Path, upstream: Path) -> None:
    from tansaku.application.ports import RepoTooLarge

    with pytest.raises(RepoTooLarge):
        source(tmp_path, max_total_bytes=1).prepare(spec(upstream))
    assert not list((tmp_path / "work").glob("*/clone"))
    assert (upstream / "app/main.py").read_text() == "print('v2')\n"
