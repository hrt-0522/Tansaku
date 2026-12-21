"""手元のフォルダの取り込み：ワークスペースへのコピー（ADR 0041）と、中身の指紋（ADR 0026）。

Git のコミットが無くても、同じ中身なら同じ指紋になる。場所（フォルダの名前）は入れない。
"""

from __future__ import annotations

import hashlib
import os
import stat
from collections.abc import Iterator
from pathlib import Path

from tansaku.adapters.source.git import GitRunner
from tansaku.adapters.source.workspace import (
    MAX_REPO_BYTES,
    MAX_TOTAL_BYTES,
    Item,
    Report,
    locked,
    slot,
    write_workspace,
)
from tansaku.application.ports import FetchFailed, GitUnavailable, Origin, Workspace
from tansaku.domain.intake import MAX_FILE_BYTES, LocalSpec, Spec
from tansaku.languages.go import source as go_source
from tansaku.languages.python.layout import PROJECT_MARKERS, SKIP_DIRS
from tansaku.languages.rust import source as rust_source
from tansaku.languages.typescript import source as typescript_source


def _skipped(rel: Path) -> bool:
    return any(part in SKIP_DIRS or part.startswith(".") for part in rel.parts[:-1])


def _read_files(root: Path) -> Iterator[Path]:
    """読む役が開くファイル（Python・TypeScript・Go・Rust とプロジェクトの印）。読まないフォルダは外す。"""
    names = set(PROJECT_MARKERS)
    for p in root.rglob("*"):
        if not p.is_file() or not (
            p.suffix == ".py"
            or go_source(p.relative_to(root))
            or rust_source(p.relative_to(root))
            or typescript_source(p)
            or p.name in names
        ):
            continue
        rel = p.relative_to(root)
        if not _skipped(rel) and not p.is_symlink():
            yield rel


class LocalSnapshot:
    """手元のフォルダ。指紋は（相対パス・中身）の並びの sha256（16 進 64 文字）。"""

    def __init__(self, files: dict[str, str] | None = None) -> None:
        self._files = files

    def fingerprint(self, root: Path) -> str:
        if self._files is not None:
            self._files.clear()
        h = hashlib.sha256()
        for rel in sorted(_read_files(root), key=lambda r: r.as_posix()):
            data = (root / rel).read_bytes()
            if self._files is not None:
                self._files[rel.as_posix()] = hashlib.sha256(data).hexdigest()
            h.update(rel.as_posix().encode())
            h.update(b"\0")
            h.update(str(len(data)).encode())
            h.update(b"\0")
            h.update(data)
        return h.hexdigest()


class LocalCopySource:
    """手元のフォルダを、Tansaku のワークスペースにコピーする（ADR 0041）。元は書き換えない。

    - git の作業ツリーなら、git の決まりで選ぶ：追跡しているファイルと、.gitignore に入っていない
      新しいファイル。中身は作業ツリーから読むので、書きかけの変更も入る（コミットだけを取る
      clone と違い、抜けない）。.gitignore の対象は数だけ数える
    - git でなければ歩いて選ぶ。読まないフォルダ（.venv・node_modules・点で始まるフォルダなど）は
      理由「ignored」で数える
    - どちらも、秘密らしいファイル・大きすぎるもの・バイナリ・リンクを除いて数える（domain.intake）
    """

    def __init__(
        self,
        base: Path,
        *,
        max_file_bytes: int = MAX_FILE_BYTES,
        max_repo_bytes: int = MAX_REPO_BYTES,
        max_total_bytes: int = MAX_TOTAL_BYTES,
    ) -> None:
        self.base = base
        self.max_file_bytes = max_file_bytes
        self.max_repo_bytes = max_repo_bytes
        self.max_total_bytes = max_total_bytes

    def prepare(self, spec: Spec) -> Workspace:
        if not isinstance(spec, LocalSpec):
            raise TypeError("LocalCopySource は手元のフォルダだけを受ける")
        src = Path(spec.path)
        if not src.is_dir():
            raise FileNotFoundError(spec.path)
        src = src.resolve()
        home = self.base / slot("local:" + str(src))
        report = Report()
        runner = _git_runner()
        listed = _git_files(runner, src, report) if runner else None
        commit = _git_head(runner, src) if runner and listed is not None else None
        rels = listed if listed is not None else _walk(src, report)
        items = (it for it in (_item(src, rel) for rel in rels) if it is not None)
        with locked(self.base / f".{home.name}.lock"):
            root, lease = write_workspace(
                home,
                src.name or "root",
                items,
                report,
                max_file_bytes=self.max_file_bytes,
                max_repo_bytes=self.max_repo_bytes,
                max_total_bytes=self.max_total_bytes,
            )
        return Workspace(
            root=root,
            lease=lease,
            repo=str(src),
            origin=Origin(
                kind="local",
                source=str(src),
                ref=None,
                commit=commit,
                excluded=report.excluded,
                samples=report.samples,
            ),
        )


def _git_runner() -> GitRunner | None:
    try:
        return GitRunner(protocols=())
    except GitUnavailable:
        return None


def _git_files(runner: GitRunner, src: Path, report: Report) -> list[str] | None:
    """git の作業ツリーなら、選ぶファイルの一覧。違えば None。"""
    try:
        if runner.run(src, "rev-parse", "--is-inside-work-tree").strip() != "true":
            return None
        out = runner.run(src, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
        ignored = runner.run(
            src, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory"
        )
    except FetchFailed:
        return None
    for rel in sorted(x for x in ignored.split("\0") if x):
        report.skip("ignored", rel.rstrip("/"))
    seen: dict[str, None] = {}
    for rel in out.split("\0"):
        if rel:
            seen.setdefault(rel, None)
    return sorted(seen)


def _git_head(runner: GitRunner, src: Path) -> str | None:
    try:
        return runner.run(src, "rev-parse", "--verify", "-q", "HEAD").strip() or None
    except FetchFailed:
        return None  # まだコミットが無い


def _walk(src: Path, report: Report) -> list[str]:
    rels: list[str] = []
    for dirpath, dirs, names in os.walk(src, followlinks=False):
        here = Path(dirpath)
        keep = []
        for d in sorted(dirs):
            rel = (here / d).relative_to(src).as_posix()
            if (here / d).is_symlink():
                rels.append(rel)  # リンクとして数える
            elif d in SKIP_DIRS or (d.startswith(".") and not _is_secret_dir(d)):
                report.skip("ignored", rel)
            else:
                keep.append(d)
        dirs[:] = keep
        rels += [(here / n).relative_to(src).as_posix() for n in sorted(names)]
    return rels


def _is_secret_dir(name: str) -> bool:
    # .ssh などは歩いて中を「secret」として数える（黙って ignored にしない）
    return name in (".ssh", ".aws", ".gnupg", ".docker")


def _item(src: Path, rel: str) -> Item | None:
    p = src / rel
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return None  # 追跡しているが作業ツリーで消したもの。今の中身には無い
    if stat.S_ISLNK(st.st_mode):
        return Item(rel=rel, size=st.st_size, read=lambda: b"", symlink=True)
    if stat.S_ISDIR(st.st_mode):
        return Item(rel=rel, size=0, read=lambda: b"", submodule=True)
    return Item(rel=rel, size=st.st_size, read=p.read_bytes)


class LocalSourceFiles:
    """手元（作業フォルダ）のファイルを読む。root の外を指す名前は読まない。"""

    def read_text(self, root: Path, rel: str) -> str:
        base = root.resolve()
        path = (base / rel).resolve()
        if not path.is_relative_to(base):
            raise PermissionError(rel)
        return path.read_text(encoding="utf-8", errors="replace")
