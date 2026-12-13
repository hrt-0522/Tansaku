"""取り込みの決まり：受ける文字列と、ワークスペースに入れないファイル（ADR 0020・0041）。

決まりはここだけに書き、Git と手元のアダプターが同じものを使う。道具（git）は知らない。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import PurePosixPath

MAX_FILE_BYTES = 5 * 1024 * 1024
"""1 つのファイルの上限。超えたら理由「too_large」で除き、数を返す。"""

REASONS = ("secret", "too_large", "binary", "symlink", "submodule", "ignored")
"""除いた理由。ignored は .gitignore の対象（Git の手元のフォルダだけ数える）。"""


class SourceRejected(ValueError):
    """受けない形の取り込み元。文に鍵は入れない。"""


@dataclass(frozen=True)
class GitSpec:
    url: str  # 渡された URL（鍵は入らない形だけ受ける）
    host: str  # 小文字のホスト名（鍵を探す名前）
    key: str  # 同じリポジトリを同じに見る名前（ホスト[:ポート]/パス、.git なし）
    name: str  # リポジトリの名前（ワークスペースの根のフォルダの名前）
    ref: str | None = None  # ブランチ・タグ・コミット。None は既定のブランチ


@dataclass(frozen=True)
class LocalSpec:
    path: str  # ~ を開いた絶対パス


Spec = GitSpec | LocalSpec

_HOST = r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?"
_PATH = r"[A-Za-z0-9._~][A-Za-z0-9._~/-]*"
_USER = r"[A-Za-z0-9][A-Za-z0-9._-]*"
_HTTPS = re.compile(rf"https://(?P<host>{_HOST})(?::(?P<port>\d{{1,5}}))?/(?P<path>{_PATH})")
_SSH = re.compile(
    rf"ssh://(?:{_USER}@)?(?P<host>{_HOST})(?::(?P<port>\d{{1,5}}))?/(?P<path>{_PATH})"
)
_SCP = re.compile(rf"{_USER}@(?P<host>{_HOST}):(?P<path>{_PATH})")
_REF = re.compile(r"[A-Za-z0-9._][A-Za-z0-9._/-]{0,199}")


def _clean_path(path: str) -> str:
    parts = [p for p in path.split("/") if p]
    if not parts or any(p in (".", "..") for p in parts):
        raise SourceRejected("リポジトリのパスがおかしい")
    last = parts[-1].removesuffix(".git")
    if not last:
        raise SourceRejected("リポジトリのパスがおかしい")
    return "/".join(parts[:-1] + [last])


def _check_ref(ref: str) -> str:
    if not _REF.fullmatch(ref) or ".." in ref or ref.endswith((".", "/", ".lock")):
        raise SourceRejected("ブランチ・タグ・コミットの名前に使えない文字がある")
    return ref


def classify_source(text: str, ref: str | None = None) -> Spec:
    """利用者が渡した文字列を、Git の URL か手元のフォルダに分ける。どちらでもなければ断る。

    受ける URL は https://・ssh://・user@host:path の形だけ（ADR 0020）。鍵入りの URL は断る。
    """
    s = text.strip()
    ref = ref.strip() if ref else None
    if not s:
        raise SourceRejected("取り込み元が空")
    if any(c.isspace() or ord(c) < 0x20 or ord(c) == 0x7F for c in s):
        raise SourceRejected("取り込み元に空白か制御文字がある")
    m = _HTTPS.fullmatch(s) or _SSH.fullmatch(s) or _SCP.fullmatch(s)
    if m is not None:
        host = m["host"].lower()
        port = m.groupdict().get("port")
        path = _clean_path(m["path"])
        key = f"{host}:{port}/{path}" if port else f"{host}/{path}"
        return GitSpec(
            url=s,
            host=host,
            key=key,
            name=path.rsplit("/", 1)[-1],
            ref=_check_ref(ref) if ref else None,
        )
    if "://" in s or "::" in s or re.match(r"[^/~.]*@", s):
        raise SourceRejected(
            "受けない URL の形です。https://・ssh://・git@ホスト:パス の形だけ受けます"
            "（鍵は URL に入れず、設定の画面で入れてください）"
        )
    if ref:
        raise SourceRejected("手元のフォルダには、ブランチ・タグ・コミットを付けられない")
    return LocalSpec(os.path.abspath(os.path.expanduser(s)))


_SECRET_NAMES = (
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.keystore",
    "*.jks",
    "id_rsa*",
    "id_dsa*",
    "id_ecdsa*",
    "id_ed25519*",
    ".netrc",
    "_netrc",
    ".pgpass",
    ".npmrc",
    ".pypirc",
    ".git-credentials",
    "credentials.json",
    "service-account*.json",
    "*.tfstate",
    "*.tfstate.*",
    "secrets.yaml",
    "secrets.yml",
    "secrets.json",
    "secrets.toml",
)
_SECRET_DIRS = (".ssh", ".aws", ".gnupg", ".docker")
_NOT_SECRET = (".env.example", ".env.sample", ".env.template", ".env.dist", ".env.defaults")


def is_secret(rel_path: str) -> bool:
    """名前から秘密らしいかを決める。中身は見ない（中身の形の検査は ADR 0029 の PR の検査）。"""
    p = PurePosixPath(rel_path)
    name = p.name
    if name in _NOT_SECRET:
        return False
    if any(part in _SECRET_DIRS for part in p.parts[:-1]):
        return True
    return any(fnmatchcase(name, pat) for pat in _SECRET_NAMES)


def exclusion_reason(
    rel_path: str,
    *,
    size: int,
    symlink: bool,
    head: bytes,
    max_file_bytes: int = MAX_FILE_BYTES,
) -> str | None:
    """ワークスペースに入れない理由。入れるなら None。順は 秘密 → リンク → 大きさ → バイナリ。

    head はファイルの頭（8000 バイトまで）。NUL があればバイナリと見る（git と同じ見方）。
    """
    if is_secret(rel_path):
        return "secret"
    if symlink:
        return "symlink"
    if size > max_file_bytes:
        return "too_large"
    if b"\0" in head[:8000]:
        return "binary"
    return None
