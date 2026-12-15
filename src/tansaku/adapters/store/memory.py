"""メモリの置き場。テストの偽物と、置き場の口の約束の見本に使う。"""

from __future__ import annotations

import copy
from collections.abc import Iterable
from typing import Any

from tansaku.application.ports import SourceRecord
from tansaku.domain.map import CodeMap, EdgeKind, MapKey
from tansaku.domain.reach import reach


class MemoryGraphStore:
    def __init__(self) -> None:
        self._maps: dict[MapKey, CodeMap] = {}
        self._records: dict[str, SourceRecord] = {}
        self._progress: dict[tuple[str, str], tuple[Any, str]] = {}

    def save(self, key: MapKey, code_map: CodeMap) -> None:
        self._maps[key] = copy.deepcopy(code_map)

    def load(self, key: MapKey) -> CodeMap | None:
        m = self._maps.get(key)
        return copy.deepcopy(m) if m is not None else None

    def has(self, key: MapKey) -> bool:
        return key in self._maps

    def reach(
        self,
        key: MapKey,
        entries: Iterable[str],
        kinds: frozenset[EdgeKind],
        *,
        max_depth: int | None = None,
    ) -> dict[str, int]:
        return reach(self._maps[key], entries, kinds, max_depth=max_depth)

    def remember(self, record: SourceRecord) -> None:
        self._records[record.id] = record

    def record(self, record_id: str) -> SourceRecord | None:
        return self._records.get(record_id)

    def records(self) -> list[SourceRecord]:
        return sorted(self._records.values(), key=lambda r: (r.updated_at, r.id), reverse=True)

    def forget(self, record_id: str) -> SourceRecord | None:
        rec = self._records.pop(record_id, None)
        if rec is None:
            return None
        for k in [k for k in self._progress if k[0] == record_id]:
            del self._progress[k]
        rest = list(self._records.values())
        if not any(r.key.repo == rec.key.repo for r in rest):
            for mk in [mk for mk in self._maps if mk.repo == rec.key.repo]:
                del self._maps[mk]
        elif not any(r.key == rec.key for r in rest):
            self._maps.pop(rec.key, None)
        return rec

    def put_progress(self, map_id: str, key: str, value: Any, updated_at: str) -> None:
        self._progress[(map_id, key)] = (copy.deepcopy(value), updated_at)

    def progress(self, map_id: str) -> dict[str, tuple[Any, str]]:
        return {
            k: (copy.deepcopy(v), at)
            for (m, k), (v, at) in sorted(self._progress.items())
            if m == map_id
        }

    def delete_progress(self, map_id: str, key: str) -> None:
        self._progress.pop((map_id, key), None)

    def close(self) -> None:
        self._maps.clear()
        self._records.clear()
        self._progress.clear()


class MemoryInsightStore:
    """解説の置き場（メモリ）。テストの偽物と、口の約束の見本に使う。"""

    def __init__(self) -> None:
        self._items: dict[tuple[str, str], tuple[str, dict[str, Any]]] = {}
        self._consent: dict[str, bool] = {}

    def get(self, kind: str, key: str, digest: str) -> dict[str, Any] | None:
        got = self._items.get((kind, key))
        return copy.deepcopy(got[1]) if got and got[0] == digest else None

    def latest(self, kind: str, key: str) -> dict[str, Any] | None:
        got = self._items.get((kind, key))
        return copy.deepcopy(got[1]) if got else None

    def put(self, kind: str, key: str, digest: str, payload: dict[str, Any]) -> None:
        self._items[(kind, key)] = (digest, copy.deepcopy(payload))

    def prune(self, kind: str, repo: str, keep: set[str]) -> int:
        prefix = repo + "\0"
        gone = [
            k for k in self._items if k[0] == kind and k[1].startswith(prefix) and k[1] not in keep
        ]
        for k in gone:
            del self._items[k]
        return len(gone)

    def has(self, kind: str, key: str) -> bool:
        return (kind, key) in self._items

    def consent(self, repo: str) -> bool | None:
        return self._consent.get(repo)

    def set_consent(self, repo: str, allow: bool) -> None:
        self._consent[repo] = allow

    def forget_repo(self, repo: str) -> None:
        prefix = repo + "\0"
        for k in [k for k in self._items if k[1].startswith(prefix)]:
            del self._items[k]
        self._consent.pop(repo, None)
