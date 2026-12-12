"""入口から地図をたどる。置き場に寄らない手順で、置き場のアダプターの答えを比べる元にもする。"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable

from code_reading_assistant.domain.map import CodeMap, EdgeKind


def reach(
    m: CodeMap,
    entries: Iterable[str],
    kinds: frozenset[EdgeKind],
    *,
    max_depth: int | None = None,
) -> dict[str, int]:
    """入口から選んだ種類のつながりでたどり、届いた点と最短の深さを返す（幅優先で 1 回ずつ）。"""
    out: dict[str, list[str]] = defaultdict(list)
    for e in m.edges:
        if e.kind in kinds and e.dst is not None:
            out[e.src].append(e.dst)
    depth: dict[str, int] = {}
    queue: deque[str] = deque()
    for entry in entries:
        if entry not in depth:
            depth[entry] = 0
            queue.append(entry)
    while queue:
        node = queue.popleft()
        d = depth[node]
        if max_depth is not None and d >= max_depth:
            continue
        for nxt in out[node]:
            if nxt not in depth:
                depth[nxt] = d + 1
                queue.append(nxt)
    return depth
