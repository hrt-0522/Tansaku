import hashlib
import subprocess
from pathlib import Path

import pytest

from tansaku.adapters.source.verified_git import verified_sources
from tansaku.adapters.source.workspace import slot
from tansaku.application.ports import Origin
from tansaku.domain.readings import Reading, Readings


def test_local_objects_only(tmp_path: Path) -> None:
    src = tmp_path / "repo"
    src.mkdir()

    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args],
            cwd=src,
            text=True,
        ).strip()

    git("init", "-q")
    path = "a[1].py"

    def commit(text: str) -> Reading:
        (src / path).write_bytes(text.encode())
        git("add", ".")
        git("commit", "-qm", "change")
        return Reading(
            git("rev-parse", "HEAD"), "map", {path: hashlib.sha256(text.encode()).hexdigest()}
        )

    old = commit("x=1\r\n")
    new = commit("x=2\n")
    local = Origin("local", str(src), None, new.commit, {}, {})
    pair = Readings("repo", new, old)
    marker = tmp_path / "executed"
    (src / ".gitattributes").write_text("*.py filter=probe diff=probe\n")
    for key in (
        "filter.probe.smudge",
        "filter.probe.clean",
        "diff.probe.textconv",
        "diff.external",
        "core.fsmonitor",
    ):
        git("config", key, f"touch {marker}")
    git("replace", "HEAD~1", "HEAD")
    assert verified_sources(tmp_path, local, pair, path) == ("x=1\r\n", "x=2\n")
    assert not marker.exists()
    assert (src / path).read_bytes() == b"x=2\n"
    git("config", "remote.origin.promisor", "true")
    git("config", "remote.origin.url", f"ext::touch {marker}")
    git("config", "protocol.ext.allow", "always")
    for commit_id in ("--help", None, "a" * 40, new.commit):
        with pytest.raises(ValueError):
            verified_sources(
                tmp_path, local, Readings("repo", new, Reading(commit_id, "", old.files)), path
            )
    assert not marker.exists()
    remote = Origin("git", "https://example.com/x.git", None, new.commit, {}, {})
    bare = tmp_path / slot(pair.repo) / "clone"
    bare.parent.mkdir()
    git("init", "--bare", "-q", str(bare))
    (bare / "objects/info/alternates").write_text(str(src / ".git/objects") + "\n")
    assert verified_sources(tmp_path, remote, pair, path) == ("x=1\r\n", "x=2\n")
