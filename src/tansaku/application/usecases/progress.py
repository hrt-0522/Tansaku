"""地図ごとの学んだ記録（Issue #112）：ガイドの進み具合・答え・たどった道・ロードマップの読んだ印。

画面が形を決める値を、地図の id と鍵で残す。置き場は地図と同じ DuckDB（ADR 0043）。
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

from tansaku.application.ports import ProgressStore

MAX_BYTES = 256 * 1024
_KEY = re.compile(r"[a-z0-9._-]{1,100}")


class InvalidProgress(ValueError):
    """鍵の形が違う・値が JSON にできない。"""


class ProgressTooLarge(ValueError):
    """値が大きすぎる。"""


def check_key(key: str) -> str:
    if not _KEY.fullmatch(key):
        raise InvalidProgress("記録の鍵は英小文字・数字・. _ - の 1〜100 文字です")
    return key


def read(store: ProgressStore, map_id: str) -> dict[str, Any]:
    got = store.progress(map_id)
    return {
        "items": {k: v for k, (v, _at) in got.items()},
        "updated_at": {k: at for k, (_v, at) in got.items()},
    }


def save(store: ProgressStore, map_id: str, key: str, value: Any) -> dict[str, Any]:
    check_key(key)
    try:
        size = len(json.dumps(value, ensure_ascii=False).encode())
    except (TypeError, ValueError):
        raise InvalidProgress("値は JSON にできるものにしてください") from None
    if size > MAX_BYTES:
        raise ProgressTooLarge(f"記録が大きすぎます（{MAX_BYTES // 1024} KiB まで）")
    store.put_progress(
        map_id, key, value, datetime.now().astimezone().isoformat(timespec="seconds")
    )
    return read(store, map_id)


def delete(store: ProgressStore, map_id: str, key: str) -> dict[str, Any]:
    check_key(key)
    store.delete_progress(map_id, key)
    return read(store, map_id)
