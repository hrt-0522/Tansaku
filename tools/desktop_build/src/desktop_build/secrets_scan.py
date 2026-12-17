"""作った .app に秘密の値が入っていないかを確かめる（Issue #247）。

配る .app の中のファイルを全部読み、次を探す。見つけた値そのものは返さない（場所と種類だけ）。
- 秘密の値の形：Anthropic の API キー・setup token、GitHub のトークン、AWS のアクセスキー、秘密鍵
- 入ってはいけないファイル：.env、engine.json（起動ごとの合い言葉）、地図の DuckDB、ワークスペース、
  認証のファイル（.netrc・.git-credentials・ssh の鍵など）

LLM の認証と Git の鍵は、利用者の Mac のキーチェーンにだけ残す（ADR 0034）。.app には入らない。
"""

from __future__ import annotations

import fnmatch
import os
import re
from dataclasses import dataclass
from pathlib import Path

# 頭の文字だけ（キーの形を見分けるための文字列）は拾わないよう、本体の長さも求める
SECRETS: tuple[tuple[str, re.Pattern[bytes]], ...] = (
    ("Anthropic のトークン", re.compile(rb"sk-ant-[a-z]{2,6}\d{2}-[A-Za-z0-9_-]{60,}")),
    ("GitHub のトークン", re.compile(rb"gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{60,}")),
    ("AWS のアクセスキー", re.compile(rb"(?<![A-Z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Z0-9])")),
    ("秘密鍵", re.compile(rb"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----\r?\n[A-Za-z0-9+/=]")),
)
FORBIDDEN = (
    ".codex",
    "auth.json",
    ".env",
    ".env.*",
    "engine.json",
    "maps.duckdb*",
    "workspaces",
    ".netrc",
    ".git-credentials",
    "credentials.json",
    "id_rsa*",
    "id_ed25519*",
    "*.pem",
    ".claude",
    ".claude.json",
)
CHUNK = 8 * 1024 * 1024
OVERLAP = 512


@dataclass(frozen=True)
class Finding:
    path: str
    kind: str


def _forbidden(name: str) -> bool:
    return any(fnmatch.fnmatch(name, pat) for pat in FORBIDDEN)


def _scan_file(path: Path) -> list[str]:
    kinds: list[str] = []
    tail = b""
    with path.open("rb") as f:
        while chunk := f.read(CHUNK):
            data = tail + chunk
            for kind, pat in SECRETS:
                if kind not in kinds and pat.search(data):
                    kinds.append(kind)
            tail = data[-OVERLAP:]
    return kinds


def scan(root: Path) -> list[Finding]:
    found: list[Finding] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        here = Path(dirpath)
        for d in sorted(dirnames):
            if _forbidden(d):
                found.append(Finding(str((here / d).relative_to(root)), "入ってはいけないファイル"))
        dirnames[:] = sorted(d for d in dirnames if not _forbidden(d))
        for name in sorted(filenames):
            p = here / name
            rel = str(p.relative_to(root))
            if _forbidden(name):
                found.append(Finding(rel, "入ってはいけないファイル"))
                continue
            if p.is_symlink() or not p.is_file():
                continue
            found.extend(Finding(rel, k) for k in _scan_file(p))
    return found
