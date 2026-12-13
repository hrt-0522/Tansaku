"""メモリの置き場。テストの偽物と、置き場の口の約束の見本に使う。"""

from __future__ import annotations

import copy
from collections.abc import Iterable

from tansaku.application.ports import SourceRecord
from tansaku.domain.map import CodeMap, EdgeKind, MapKey
from tansaku.domain.reach import reach


class MemoryGraphStore:
    def __init__(self) -> None:
        self._maps: dict[MapKey, CodeMap] = {}
        self._records: dict[str, SourceRecord] = {}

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

    def close(self) -> None:
        self._maps.clear()
        self._records.clear()
