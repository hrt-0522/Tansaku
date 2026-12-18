"""既存の地図で、選択した関数に至る呼び出しを逆向きに調べる。"""

from collections import defaultdict, deque
from dataclasses import asdict
from typing import Any

from tansaku.domain.map import CodeMap, Edge, EdgeKind, EdgeStatus, NodeKind

MAX_CALLERS = 100
MAX_DEPTH = 12
MAX_PATHS_PER_STATUS = 3
MAX_STEPS = 5000
MAX_ITEMS = 100


def impact(code_map: CodeMap, node_id: str) -> dict[str, Any]:
    nodes = {n.id: n for n in code_map.nodes}
    if node_id not in nodes or nodes[node_id].kind != NodeKind.FUNCTION:
        raise KeyError(node_id)

    incoming: dict[str, list[Edge]] = defaultdict(list)
    unresolved = []
    for edge in code_map.edges:
        if edge.kind not in (EdgeKind.CALLS, EdgeKind.DEPENDS) or edge.src not in nodes:
            continue
        if edge.status == EdgeStatus.UNRESOLVED:
            unresolved.append(edge)
        elif edge.dst and edge.status in (EdgeStatus.RESOLVED, EdgeStatus.CANDIDATE):
            incoming[edge.dst].append(edge)

    def location(e: Edge) -> dict[str, Any]:
        return {"id": e.src, "file": nodes[e.src].path, "line": e.line or nodes[e.src].line_start}

    # 幅優先。経路内の再訪だけを除き、合流した先にも別経路を伝える。
    queue: deque[tuple[str, list[dict[str, Any]], bool]] = deque([(node_id, [], False)])
    callers: dict[str, dict[str, Any]] = {}
    counts: dict[tuple[str, bool], int] = defaultdict(int)
    truncated = False
    steps = 0
    while queue and steps < MAX_STEPS:
        current, path, candidate = queue.popleft()
        for edge in incoming.get(current, []):
            steps += 1
            if steps > MAX_STEPS:
                truncated = True
                break
            src = edge.src
            if src == node_id or any(step["id"] == src for step in path):
                continue
            if len(path) >= MAX_DEPTH or (src not in callers and len(callers) >= MAX_CALLERS):
                truncated = True
                continue
            via_candidate = candidate or edge.status == EdgeStatus.CANDIDATE
            route = [location(edge) | {"status": str(edge.status)}, *path]
            caller = callers.setdefault(src, {"id": src, "depth": len(route), "paths": []})
            if route in caller["paths"]:
                continue
            # 候補経由が先に到着しても、解決済みだけの経路の枠を残す。
            key = (src, via_candidate)
            if counts[key] >= MAX_PATHS_PER_STATUS:
                truncated = True
                continue
            counts[key] += 1
            caller["paths"].append(route)
            queue.append((src, route, via_candidate))

    reached = {node_id, *callers}
    entries = [asdict(e) for e in code_map.entry_points if e.node_id in reached]
    unknown = [location(e) for e in unresolved if e.src in reached]
    return {
        "callers": list(callers.values()),
        "entries": entries[:MAX_ITEMS],
        "unresolved": unknown[:MAX_ITEMS],
        "truncated": truncated or bool(queue) or max(len(entries), len(unknown)) > MAX_ITEMS,
    }
