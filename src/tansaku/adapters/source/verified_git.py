"""既存のオブジェクトだけを読み、取り込み時の指紋を照合する（ADR 0097）。"""

import hashlib
import re
from pathlib import Path

from tansaku.adapters.source.git import GitRunner, git_env
from tansaku.adapters.source.workspace import slot
from tansaku.application.ports import FetchFailed, GitUnavailable, Origin
from tansaku.domain.intake import MAX_FILE_BYTES
from tansaku.domain.readings import Reading, Readings

_OID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


class FingerprintMismatch(ValueError):
    """取り込み時と Git の内容が異なる。"""


def _blob(runner: GitRunner, repo: Path, reading: Reading, file: str) -> str | None:
    commit = reading.commit
    if not commit or not _OID.fullmatch(commit):
        raise ValueError

    def git(*args: str) -> str:
        return runner.run(
            repo, "--no-replace-objects", "--no-lazy-fetch", "--literal-pathspecs", *args, timeout=5
        )

    entry = git("ls-tree", "-zl", commit, "--", file)
    digest = reading.files.get(file)
    if bool(entry) != bool(digest):
        raise FingerprintMismatch
    if not entry and digest is None:
        return None
    meta, name = entry.removesuffix("\0").split("\t", 1)
    mode, kind, oid, size = meta.split()
    if (
        not digest
        or name != file
        or mode not in ("100644", "100755")
        or kind != "blob"
        or not _OID.fullmatch(oid)
        or int(size) > MAX_FILE_BYTES
    ):
        raise ValueError
    content = git("cat-file", "blob", oid)
    raw = content.encode(errors="surrogateescape")
    if len(raw) != int(size) or hashlib.sha256(raw).hexdigest() != digest:
        raise FingerprintMismatch
    return raw.decode("utf-8")


def verified_sources(
    work: Path, origin: Origin, pair: Readings, file: str
) -> tuple[str | None, str | None]:
    if not pair.previous or not file or any(p in ("", ".", "..") for p in file.split("/")):
        raise ValueError
    if origin.kind == "local":
        repo = Path(origin.source)
    elif origin.kind == "git":
        repo = work / slot(pair.repo) / "clone"
        if repo.parent.is_symlink() or not (repo / "HEAD").is_file():
            raise ValueError
    else:
        raise ValueError
    if repo.is_symlink() or not repo.is_absolute():
        raise ValueError
    env = git_env()
    env.update(GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    try:
        runner = GitRunner(protocols=(), env=env)
        return _blob(runner, repo, pair.previous, file), _blob(runner, repo, pair.current, file)
    except (FetchFailed, GitUnavailable, OSError):
        raise ValueError from None
