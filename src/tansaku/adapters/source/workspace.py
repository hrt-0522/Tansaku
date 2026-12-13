"""ワークスペースを書く：選んだファイルを、除く決まりに通してから作業フォルダに置く（ADR 0041）。

手元と Git のアダプターが同じものを使う。書いたファイルは読むだけ（0o444）にする。
"""

from __future__ import annotations

import fcntl
import hashlib
import os
import shutil
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from tansaku.application.ports import RepoTooLarge
from tansaku.domain.intake import MAX_FILE_BYTES, REASONS, exclusion_reason

MAX_REPO_BYTES = 1024 * 1024 * 1024
"""1 つのワークスペースに書く大きさの上限（1 GiB）。"""
MAX_FILES = 200_000
MAX_TOTAL_BYTES = 10 * 1024 * 1024 * 1024
"""置き場（workspaces/）全体の上限（10 GiB）。超えたら、長く使っていないものから消す。"""
SAMPLES = 20


@dataclass(frozen=True)
class Item:
    rel: str  # 根からの相対パス（/ 区切り）
    size: int
    read: Callable[[], bytes]
    symlink: bool = False
    submodule: bool = False


@dataclass
class Report:
    excluded: dict[str, int] = field(default_factory=lambda: dict.fromkeys(REASONS, 0))
    samples: dict[str, list[str]] = field(default_factory=dict)
    files: int = 0
    bytes: int = 0

    def skip(self, reason: str, rel: str, count: int = 1) -> None:
        self.excluded[reason] = self.excluded.get(reason, 0) + count
        s = self.samples.setdefault(reason, [])
        if len(s) < SAMPLES:
            s.append(rel)


def slot(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def _safe_rel(rel: str) -> PurePosixPath | None:
    p = PurePosixPath(rel)
    if p.is_absolute() or not p.parts or any(x in ("", ".", "..") for x in p.parts):
        return None
    return p


def write_workspace(
    dest: Path,
    items: Iterable[Item],
    report: Report,
    *,
    max_file_bytes: int = MAX_FILE_BYTES,
    max_repo_bytes: int = MAX_REPO_BYTES,
    max_files: int = MAX_FILES,
) -> Path:
    """items を dest に書く。dest に前のものがあれば、書き終えてから入れ替える。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.parent / f".tmp-{os.getpid()}-{time.monotonic_ns()}"
    build = tmp / dest.name
    build.mkdir(parents=True)
    try:
        for it in items:
            rel = _safe_rel(it.rel)
            if rel is None:
                report.skip("symlink", it.rel)  # 外を指すパス
                continue
            if it.submodule:
                report.skip("submodule", it.rel)
                continue
            reason = exclusion_reason(
                it.rel, size=it.size, symlink=it.symlink, head=b"", max_file_bytes=max_file_bytes
            )
            if reason is not None:
                report.skip(reason, it.rel)
                continue
            data = it.read()
            reason = exclusion_reason(
                it.rel,
                size=len(data),
                symlink=False,
                head=data[:8000],
                max_file_bytes=max_file_bytes,
            )
            if reason is not None:
                report.skip(reason, it.rel)
                continue
            report.files += 1
            report.bytes += len(data)
            if report.bytes > max_repo_bytes or report.files > max_files:
                raise RepoTooLarge(
                    f"取り込むものが上限を超えました（{max_repo_bytes // (1024 * 1024)} MiB・"
                    f"{max_files} ファイルまで）"
                )
            out = build.joinpath(*rel.parts)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
            out.chmod(0o444)
        old = dest.parent / f".old-{os.getpid()}-{time.monotonic_ns()}"
        if dest.exists():
            dest.rename(old)
        build.rename(dest)
        _rmtree(old)
        return dest
    finally:
        _rmtree(tmp)


def _rmtree(p: Path) -> None:
    if p.exists():
        shutil.rmtree(p, ignore_errors=True)


@contextmanager
def locked(path: Path) -> Iterator[None]:
    """ほかのプロセスと同じワークスペースを同時に書かない。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _size(p: Path) -> int:
    total = 0
    for dirpath, _dirs, names in os.walk(p):
        for n in names:
            try:
                total += os.lstat(os.path.join(dirpath, n)).st_size
            except OSError:
                pass
    return total


def touch(slot_dir: Path) -> None:
    slot_dir.mkdir(parents=True, exist_ok=True)
    (slot_dir / ".used").touch()


def prune(base: Path, keep: Path, max_total_bytes: int = MAX_TOTAL_BYTES) -> list[Path]:
    """置き場全体が上限を超えたら、長く使っていないものから消す。keep は消さない。"""
    if not base.is_dir():
        return []
    slots = [d for d in base.iterdir() if d.is_dir() and not d.name.startswith(".")]
    sizes = {d: _size(d) for d in slots}
    total = sum(sizes.values())
    removed: list[Path] = []

    def used(d: Path) -> float:
        try:
            return (d / ".used").stat().st_mtime
        except OSError:
            return 0.0

    for d in sorted(slots, key=used):
        if total <= max_total_bytes:
            break
        if d == keep:
            continue
        _rmtree(d)
        total -= sizes[d]
        removed.append(d)
    return removed
