"""Python の読み込みの動きを含めて、入口から届く点を求める（ADR 0010）。

流れのつながり（calls・depends・references・decorated_by と、関数の中の関数の contains）に、
次の読み込みの動きを足す。
- どの点も、届けばそのモジュールが読み込まれている（点 → そのモジュール）
- import されたモジュールは読み込まれる（import する側 → される側のモジュール）
- __init__・__new__ が動けば、そのクラスの値ができている（→ クラス。__eq__ などはクラスからたどる）
- モジュールが読み込まれれば、上の段の文が動く（モジュール → モジュールの上の段の呼び出し）
"""

from __future__ import annotations

from collections import defaultdict, deque

from code_reading_assistant.domain.audit import Unreached
from code_reading_assistant.domain.map import CodeMap, EdgeKind, EdgeStatus, Node, NodeKind

_WALK = frozenset(
    {
        EdgeKind.CALLS,
        EdgeKind.DEPENDS,
        EdgeKind.REFERENCES,
        EdgeKind.DECORATED_BY,
        EdgeKind.CONTAINS,
    }
)
_WALK_STATUS = frozenset({EdgeStatus.RESOLVED, EdgeStatus.CANDIDATE})
_INBOUND = frozenset({EdgeKind.CALLS, EdgeKind.DEPENDS, EdgeKind.REFERENCES, EdgeKind.DECORATED_BY})
_BUILTIN_DECORATORS = frozenset({"staticmethod", "classmethod", "property"})


def _module_of(nodes: dict[str, Node], node_id: str) -> str:
    n = nodes[node_id]
    while n.kind is not NodeKind.MODULE and n.parent is not None and n.parent in nodes:
        n = nodes[n.parent]
    return n.id


def cover_edges(m: CodeMap) -> list[tuple[str, str]]:
    nodes = {n.id: n for n in m.nodes}
    out: list[tuple[str, str]] = []
    for e in m.edges:
        if e.dst is None or e.status not in _WALK_STATUS:
            continue
        if e.kind in _WALK and (
            e.kind is not EdgeKind.CONTAINS or nodes[e.src].kind is NodeKind.FUNCTION
        ):
            out.append((e.src, e.dst))
        if e.kind is EdgeKind.IMPORTS and e.status is EdgeStatus.RESOLVED:
            out.append((e.src, _module_of(nodes, e.dst)))
    for n in m.nodes:
        if n.kind is not NodeKind.MODULE:
            out.append((n.id, _module_of(nodes, n.id)))
        if n.kind is NodeKind.FUNCTION and n.name in ("__init__", "__new__") and n.parent:
            out.append((n.id, n.parent))
    return out


def reached(m: CodeMap) -> set[str]:
    adj: dict[str, list[str]] = defaultdict(list)
    for src, dst in cover_edges(m):
        adj[src].append(dst)
    seen = {e.node_id for e in m.entry_points}
    queue = deque(sorted(seen))
    while queue:
        for nxt in adj[queue.popleft()]:
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return seen


def unreachable_functions(m: CodeMap) -> list[Unreached]:
    """どの入口からも届かない関数を、手がかり付きで id の順に返す。"""
    seen = reached(m)
    ext_decorated = {
        e.src
        for e in m.edges
        if e.kind is EdgeKind.DECORATED_BY
        and e.status is EdgeStatus.EXTERNAL
        and e.raw not in _BUILTIN_DECORATORS
    }
    inbound = {e.dst for e in m.edges if e.kind in _INBOUND and e.dst is not None}
    out: list[Unreached] = []
    for n in m.nodes:
        if n.kind is not NodeKind.FUNCTION or n.id in seen:
            continue
        if n.id in ext_decorated:
            hint = "external_decorator"
        elif n.id not in inbound:
            hint = "no_inbound"
        else:
            hint = "only_from_unreached"
        out.append(Unreached(n.id, hint))
    return sorted(out)
