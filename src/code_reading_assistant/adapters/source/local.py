"""手元のフォルダの取り込み：読む役が読むファイルの中身から指紋を作る（ADR 0026）。

Git のコミットが無くても、同じ中身なら同じ指紋になる。場所（フォルダの名前）は入れない。
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from pathlib import Path

from code_reading_assistant.languages.python.layout import PROJECT_MARKERS, SKIP_DIRS


def _skipped(rel: Path) -> bool:
    return any(part in SKIP_DIRS or part.startswith(".") for part in rel.parts[:-1])


def _read_files(root: Path) -> Iterator[Path]:
    """読む役が開くファイル（.py とプロジェクトの印）。読まないフォルダは外す。"""
    names = set(PROJECT_MARKERS)
    for p in root.rglob("*"):
        if not p.is_file() or not (p.suffix == ".py" or p.name in names):
            continue
        rel = p.relative_to(root)
        if not _skipped(rel):
            yield rel


class LocalSnapshot:
    """手元のフォルダ。指紋は（相対パス・中身）の並びの sha256（16 進 64 文字）。"""

    def fingerprint(self, root: Path) -> str:
        h = hashlib.sha256()
        for rel in sorted(_read_files(root), key=lambda r: r.as_posix()):
            data = (root / rel).read_bytes()
            h.update(rel.as_posix().encode())
            h.update(b"\0")
            h.update(str(len(data)).encode())
            h.update(b"\0")
            h.update(data)
        return h.hexdigest()
