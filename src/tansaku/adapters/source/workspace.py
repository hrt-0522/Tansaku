"""ワークスペースを書く：選んだファイルを、除く決まりに通してから作業フォルダに置く（ADR 0041）。

手元と Git のアダプターが同じものを使う。書いたファイルは読むだけ（0o444）にする。
"""

from __future__ import annotations

import fcntl
import hashlib
import os
import re
import shutil
import weakref
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import BinaryIO
from uuid import uuid4

from tansaku.application.ports import RepoTooLarge
from tansaku.domain.intake import MAX_FILE_BYTES, REASONS, exclusion_reason

MAX_REPO_BYTES = 1024 * 1024 * 1024
"""1 つのワークスペースに書く大きさの上限（1 GiB）。"""
MAX_FILES = 200_000
MAX_TOTAL_BYTES = 10 * 1024 * 1024 * 1024
"""置き場（workspaces/）全体の上限（10 GiB）。未使用の世代だけを回収する。"""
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
    home: Path,
    name: str,
    items: Iterable[Item],
    report: Report,
    *,
    max_file_bytes: int = MAX_FILE_BYTES,
    max_repo_bytes: int = MAX_REPO_BYTES,
    max_total_bytes: int = MAX_TOTAL_BYTES,
    max_files: int = MAX_FILES,
) -> tuple[Path, Lease]:
    """新しい世代だけに書く。公開中のパスは動かさない（Issue #293）。"""
    if name in ("", ".", "..") or Path(name).name != name:
        raise ValueError("不正なワークスペース名")
    if home.is_symlink():
        raise PermissionError(home)
    generation = home / f"gen-{uuid4().hex}"
    build = generation / "ws" / name
    generation.mkdir(parents=True)
    try:
        # 書き込み途中でも、ほかの取り込みによる回収から保護する。
        with locked(home.parent / ".capacity.lock"):
            lease = Lease(generation, create=True)
        build.mkdir(parents=True)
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
        with locked(home.parent / ".capacity.lock"):
            if _size(home.parent) > max_total_bytes:
                _prune_unused(home.parent)
                if _size(home.parent) > max_total_bytes:
                    raise RepoTooLarge("ワークスペース全体の容量の上限を超えました")
        return build, lease
    except BaseException:
        _rmtree(generation)
        raise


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


class Lease:
    """解析・閲覧・裏の解説が参照する間、別プロセスの回収も防ぐ。"""

    def __init__(self, generation: Path, *, create: bool = False) -> None:
        file = (generation / ".lease").open("xb" if create else "rb")
        fcntl.flock(file, fcntl.LOCK_SH)
        self._generation = generation
        weakref.finalize(self, _release, generation, file)

    @contextmanager
    def saving(self) -> Iterator[None]:
        """記録の確定に先立って終了時の回収を止める。保存失敗時は元に戻す。"""
        marker = self._generation / ".saved"
        marker.touch(exist_ok=False)
        try:
            yield
        except BaseException:
            with suppress(OSError):
                marker.unlink()
            raise


def _release(generation: Path, file: BinaryIO) -> None:
    file.close()
    _collect(generation)


def _collect(generation: Path) -> None:
    """他の読み手がなく、永続化もされていない自前の世代だけを消す。"""
    if (
        generation.parent.is_symlink()
        or generation.is_symlink()
        or (generation / ".lease").is_symlink()
    ):
        return
    with suppress(OSError), (generation / ".lease").open("rb") as file:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not (generation / ".saved").exists():
            _rmtree(generation)


def _prune_unused(base: Path) -> None:
    """異常終了で残ったコピーを回収する。旧形式・他のフォルダは対象外。"""
    for home in base.iterdir():
        if home.is_symlink() or not re.fullmatch("[0-9a-f]{16}", home.name):
            continue
        for generation in home.glob("gen-*"):
            if re.fullmatch("gen-[0-9a-f]{32}", generation.name):
                _collect(generation)


def _managed(base: Path, root: Path) -> Path | None:
    generation = root.parent.parent
    home = generation.parent
    if (
        home.parent != base
        or root.parent.name != "ws"
        or not re.fullmatch("[0-9a-f]{16}", home.name)
        or not re.fullmatch("gen-[0-9a-f]{32}", generation.name)
        or home.is_symlink()
        or generation.is_symlink()
    ):
        return None
    return generation


def hold(base: Path, root: Path) -> Lease | None:
    generation = _managed(base, root)
    return Lease(generation) if generation else None


def retire(base: Path, root: Path) -> bool:
    """新しい記録が確定した後、旧世代を最後の読み手に返す。"""
    generation = _managed(base, root)
    if generation is None:
        return False
    with suppress(OSError):
        (generation / ".saved").unlink(missing_ok=True)
        _collect(generation)
    return True
