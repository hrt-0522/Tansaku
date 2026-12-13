"""LLM の認証（ADR 0034）。Tansaku 用に発行したものを入れ、SDK を呼ぶときだけ渡す。

- セットアップトークン（`claude setup-token`）は CLAUDE_CODE_OAUTH_TOKEN、API キーは ANTHROPIC_API_KEY
- 使わない方の変数は空にして渡す。手元のログインやサーバーの環境に落ちないようにする
- 値は文・ログ・画面に出さない。出すのは末尾 4 文字だけ
"""

from __future__ import annotations

import re
from typing import Any

from tansaku.application.ports import CredentialStore

KINDS: dict[str, str] = {
    "setup_token": "CLAUDE_CODE_OAUTH_TOKEN",
    "api_key": "ANTHROPIC_API_KEY",
}
# 取り違えを見分ける頭。分からない頭のものは通す（形が変わっても使えるように）
_PREFIX = {"setup_token": "sk-ant-oat", "api_key": "sk-ant-api"}
_KIND = "llm.kind"
_SECRET = "llm.secret"
MIN_LENGTH = 20


class NoCredential(Exception):
    """LLM の認証が入っていない。手元のログインには落ちない。"""


class InvalidCredential(ValueError):
    """入れた値がおかしい。文に値は入れない。"""


class CredentialStoreUnavailable(RuntimeError):
    """置き場（OS のキーチェーン）が使えない。"""


def status(store: CredentialStore) -> dict[str, Any]:
    kind = store.get(_KIND)
    secret = store.get(_SECRET)
    if kind not in KINDS or not secret:
        return {"configured": False, "kind": None, "last4": None}
    return {"configured": True, "kind": kind, "last4": secret[-4:]}


def save(store: CredentialStore, kind: str, value: str) -> dict[str, Any]:
    if kind not in KINDS:
        raise InvalidCredential("種類は setup_token か api_key です")
    v = value.strip()
    if len(v) < MIN_LENGTH:
        raise InvalidCredential("値が短すぎます。発行したものをそのまま貼ってください")
    if any(c.isspace() for c in v):
        raise InvalidCredential("値の中に空白があります")
    other = next(k for k in KINDS if k != kind)
    if v.startswith(_PREFIX[other]):
        names = {"setup_token": "セットアップトークン", "api_key": "API キー"}
        raise InvalidCredential(f"{names[other]}のようです。種類を選び直してください")
    store.set(_SECRET, v)
    store.set(_KIND, kind)
    return status(store)


def clear(store: CredentialStore) -> dict[str, Any]:
    store.delete(_SECRET)
    store.delete(_KIND)
    return status(store)


def sdk_env(store: CredentialStore) -> dict[str, str]:
    """SDK の子のプロセスに渡す環境。使わない方は空にする。無ければ NoCredential。"""
    kind = store.get(_KIND)
    secret = store.get(_SECRET)
    if kind not in KINDS or not secret:
        raise NoCredential("LLM の認証が入っていません。設定の画面で入れてください")
    return {name: (secret if k == kind else "") for k, name in KINDS.items()}


# --- 非公開のリポジトリの Git の鍵（ADR 0041）。ホストごとに 1 つ ---

_GIT_HOSTS = "git.hosts"
_HOST = re.compile(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?")


def _git_name(host: str) -> str:
    return f"git.token.{host}"


def _hosts(store: CredentialStore) -> list[str]:
    raw = store.get(_GIT_HOSTS) or ""
    return sorted({h for h in raw.split(",") if h})


def _check_host(host: str) -> str:
    h = host.strip().lower()
    if not _HOST.fullmatch(h):
        raise InvalidCredential("ホストの名前がおかしい（例：github.com）")
    return h


def git_status(store: CredentialStore) -> dict[str, Any]:
    items = []
    for h in _hosts(store):
        v = store.get(_git_name(h))
        if v:
            items.append({"host": h, "last4": v[-4:]})
    return {"items": items}


def git_save(store: CredentialStore, host: str, value: str) -> dict[str, Any]:
    h = _check_host(host)
    v = value.strip()
    if len(v) < MIN_LENGTH:
        raise InvalidCredential("値が短すぎます。発行したトークンをそのまま貼ってください")
    if any(c.isspace() for c in v):
        raise InvalidCredential("値の中に空白があります")
    store.set(_git_name(h), v)
    store.set(_GIT_HOSTS, ",".join(sorted({*_hosts(store), h})))
    return git_status(store)


def git_clear(store: CredentialStore, host: str) -> dict[str, Any]:
    h = host.strip().lower()
    store.delete(_git_name(h))
    rest = [x for x in _hosts(store) if x != h]
    if rest:
        store.set(_GIT_HOSTS, ",".join(rest))
    else:
        store.delete(_GIT_HOSTS)
    return git_status(store)


def git_token(store: CredentialStore, host: str) -> str | None:
    """取り込みのときに使う鍵。無いか、置き場が使えなければ None（公開のリポジトリは読める）。"""
    try:
        return store.get(_git_name(host.lower())) or None
    except CredentialStoreUnavailable:
        return None
