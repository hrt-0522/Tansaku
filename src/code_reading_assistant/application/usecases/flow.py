"""案内役のユースケース：機能の入口から流れを取り出す（docs/design/overview.md の 3）。

届いた点から出るつながりを全部返す。結べない・外のつながりも捨てない（抜けを出さない）。
"""

from __future__ import annotations

from dataclasses import dataclass

from code_reading_assistant.domain.map import CodeMap, Edge, EdgeKind
from code_reading_assistant.domain.reach import reach

FLOW_KINDS = frozenset(
    {EdgeKind.CALLS, EdgeKind.DEPENDS, EdgeKind.REFERENCES, EdgeKind.DECORATED_BY}
)


@dataclass(frozen=True)
class FlowRow:
    depth: int  # このつながりの先の深さ（入口から出るつながりは 1）
    edge: Edge


def flow(code_map: CodeMap, entry: str, *, max_depth: int | None = None) -> list[FlowRow]:
    if entry not in {n.id for n in code_map.nodes}:
        raise KeyError(entry)
    inner = None if max_depth is None else max_depth - 1
    depth = reach(code_map, [entry], FLOW_KINDS, max_depth=inner)
    rows = [
        FlowRow(depth[e.src] + 1, e)
        for e in code_map.edges
        if e.kind in FLOW_KINDS and e.src in depth
    ]
    return sorted(rows, key=lambda r: (r.depth, r.edge.src, r.edge.line, r.edge.dst or ""))
