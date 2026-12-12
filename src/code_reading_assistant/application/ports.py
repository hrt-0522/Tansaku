"""口（ports）：取り込み・読む役・フレームワーク・置き場・LLM。中身はアダプターが持つ。

形を変えるときは ADR を足す（docs/architecture/contracts.md）。
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol

from code_reading_assistant.domain.map import CodeMap, EdgeKind, MapKey


class GraphStore(Protocol):
    """地図の置き場。置き場の道具の言葉（SQL など）を外に出さない。"""

    def save(self, key: MapKey, code_map: CodeMap) -> None:
        """地図を残す。同じ鍵の地図があれば置き換える。"""
        ...

    def load(self, key: MapKey) -> CodeMap | None: ...

    def has(self, key: MapKey) -> bool: ...

    def reach(
        self,
        key: MapKey,
        entries: Iterable[str],
        kinds: frozenset[EdgeKind],
        *,
        max_depth: int | None = None,
    ) -> dict[str, int]:
        """入口から選んだ種類のつながりでたどり、届いた点と最短の深さを返す。

        答えは domain.reach.reach と同じ。地図が無ければ KeyError。
        """
        ...

    def close(self) -> None: ...
