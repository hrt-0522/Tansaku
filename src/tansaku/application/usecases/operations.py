"""入口（Web・CLI・MCP）が同じ形で使う操作（ADR 0015）。

どれも地図だけから、JSON にそのまま出せる形を返す。LLM は使わない。
一覧は上限で切り、総数（total）を必ず返す（黙って落とさない。docs/design/ui.md の 4）。
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import asdict
from typing import Any

from tansaku.application.ports import ScopeReader
from tansaku.application.usecases import architecture
from tansaku.application.usecases.audit import unreachable_functions
from tansaku.application.usecases.checks import chapter_checks
from tansaku.application.usecases.course import chapter_outline, course
from tansaku.application.usecases.inout import entry_io
from tansaku.application.usecases.roadmap import NO_LIMITS, is_aside_module, roadmap
from tansaku.application.usecases.zoom import zoom_flow
from tansaku.domain.map import CodeMap, EdgeKind, Node, NodeKind

DEFAULT_LIMIT = 50


def _page(items: list[dict[str, Any]], offset: int, limit: int | None) -> dict[str, Any]:
    end = None if limit is None else offset + limit
    return {"total": len(items), "offset": offset, "limit": limit, "items": items[offset:end]}


def _node(n: Node) -> dict[str, Any]:
    return {
        "id": n.id,
        "kind": str(n.kind),
        "name": n.name,
        "file": n.path,
        "line": n.line_start,
        "line_end": n.line_end,
    }


def summary(code_map: CodeMap) -> dict[str, Any]:
    """地図の数。画面の上の帯に出す（FR-UI-03）。"""
    nodes = dict(sorted(Counter(str(n.kind) for n in code_map.nodes).items()))
    calls = dict(
        sorted(Counter(str(e.status) for e in code_map.edges if e.kind is EdgeKind.CALLS).items())
    )
    frameworks = dict(sorted(Counter(e.framework for e in code_map.entry_points).items()))
    return {
        "files": sum(1 for n in code_map.nodes if n.kind is NodeKind.MODULE),
        "nodes": nodes,
        "calls": calls,
        "entry_points": len(code_map.entry_points),
        "frameworks": frameworks,
        "unreached_functions": len(unreachable_functions(code_map)),
    }


def entries(
    code_map: CodeMap,
    *,
    framework: str | None = None,
    offset: int = 0,
    limit: int | None = None,
) -> dict[str, Any]:
    """入口の一覧（フレームワーク・種類・パスの順）。"""
    by_id = {n.id: n for n in code_map.nodes}
    eps = sorted(
        (e for e in code_map.entry_points if framework is None or e.framework == framework),
        key=lambda e: (e.framework, e.kind, e.path or "", e.method or "", e.node_id),
    )
    items = []
    for e in eps:
        n = by_id.get(e.node_id)
        items.append(
            {
                "node_id": e.node_id,
                "framework": e.framework,
                "kind": e.kind,
                "method": e.method,
                "path": e.path,
                "file": n.path if n else "",
                "line": n.line_start if n else 0,
            }
        )
    return _page(items, offset, limit)


def flow_view(
    code_map: CodeMap,
    entry: str,
    *,
    depth: int | None = None,
    zoom: int = 2,
    external: bool = False,
) -> dict[str, Any]:
    """入口からの流れを段で絞ったものと、出てくる点の場所（ADR 0014）。

    入口が地図に無ければ KeyError。段 3 はまだ ZoomNotReady。
    """
    z = zoom_flow(code_map, entry, zoom=zoom, external=external, max_depth=depth)
    by_id = {n.id: n for n in code_map.nodes}
    used = {entry}
    out = []
    for r in z.rows:
        e = r.edge
        used.update(x for x in (r.src, e.src, e.dst) if x is not None)
        out.append(
            {
                "depth": r.depth,
                "src": r.src,
                "via": r.via,
                "dst": e.dst,
                "kind": str(e.kind),
                "status": str(e.status),
                "reason": e.reason,
                "raw": e.raw,
                "line": e.line,
                "origin": str(e.origin),
                "confidence": None if e.confidence is None else str(e.confidence),
            }
        )
    return {
        "entry": _node(by_id[entry]),
        "zoom": z.zoom,
        "hidden": z.hidden,
        "collapsed": z.collapsed,
        "rows": out,
        "nodes": {i: _node(by_id[i]) for i in sorted(used) if i in by_id},
    }


def io_view(code_map: CodeMap, entry: str) -> dict[str, Any]:
    """入口の受け取るもの・頼る中のモジュール・外のライブラリ（FR-IO-01・02）。

    入口が地図に無ければ KeyError。
    """
    io = entry_io(code_map, entry)
    by_id = {n.id: n for n in code_map.nodes}
    return {
        "entry": _node(by_id[entry]),
        "outputs": [
            {
                "kind": str(e.kind),
                "raw": e.raw,
                "line": e.line,
                **(
                    {"methods": list(e.route_methods), "path": e.route_path}
                    if e.kind is EdgeKind.RESPONSE_MODEL and e.route_methods and e.route_path
                    else {}
                ),
            }
            for e in io.outputs
        ],
        "receives": [
            {
                "kind": r.kind,
                "id": r.id,
                "raw": r.raw,
                "depth": r.depth,
                "status": r.status,
                "line": r.line,
                "node": _node(by_id[r.id]) if r.id in by_id else None,
            }
            for r in io.receives
        ],
        "modules": [
            {
                "module": m.module,
                "layer": m.layer,
                "functions": m.functions,
                "file": by_id[m.module].path if m.module in by_id else None,
            }
            for m in io.modules
        ],
        "externals": [
            {"package": x.package, "calls": x.calls, "names": x.names} for x in io.externals
        ],
        "unresolved": io.unresolved,
    }


def unreachable(code_map: CodeMap, *, offset: int = 0, limit: int | None = None) -> dict[str, Any]:
    """どの入口からも届かない関数と手がかり。"""
    by_id = {n.id: n for n in code_map.nodes}
    items = []
    for u in unreachable_functions(code_map):
        n = by_id.get(u.node_id)
        items.append(
            {
                "node_id": u.node_id,
                "hint": u.hint,
                "file": n.path if n else "",
                "line": n.line_start if n else 0,
            }
        )
    return _page(items, offset, limit)


def roadmap_view(code_map: CodeMap, *, all_items: bool = False) -> dict[str, Any]:
    """読み方のロードマップ（docs/design/roadmap.md の 3 節の形）。all_items で上限を外す。"""
    r = roadmap(code_map, NO_LIMITS if all_items else None)
    return {
        "functions": r.functions,
        "reachable": r.reachable,
        "covered": r.covered,
        "steps": [
            {
                "id": s.id,
                "order": s.order,
                "title": s.title,
                "why": s.why,
                "how": s.how,
                "items": [dict(i.__dict__) for i in s.items],
                "omitted": s.omitted,
            }
            for s in r.steps
        ],
    }


def features_view(code_map: CodeMap) -> dict[str, Any]:
    """機能の一覧（LLM を使わない分。ADR 0037）。"""
    paths = {n.id: n.path for n in code_map.nodes}
    items = [
        {**f.__dict__, "aside": is_aside_module(f.module, paths.get(f.module, ""))}
        for f in architecture.features(code_map)
    ]
    return _page(items, 0, None)


def layers_view(code_map: CodeMap) -> dict[str, Any]:
    """層と、層の向きに逆らう呼び出し。"""
    v = architecture.layers(code_map)
    return {
        "layers": [dict(ly.__dict__) for ly in v.layers],
        "violations": [dict(x.__dict__) for x in v.violations],
    }


def _chapter_head(ch: Any) -> dict[str, Any]:
    return {
        "id": ch.id,
        "order": ch.order,
        "kind": ch.kind,
        "title": ch.title,
        "part": ch.part,
        "entry": ch.entry,
        "entries": list(ch.entries),
        "steps": len(ch.steps),
        "metrics": ch.metrics,
    }


def course_view(code_map: CodeMap) -> dict[str, Any]:
    """ロードマップの教科書の章の一覧（docs/design/course.md の 4 節の形）。ステップは章ごとに引く。"""
    c = course(code_map)
    return {
        "functions": c.functions,
        "reachable": c.reachable,
        "explained": c.explained,
        "unexplained": c.unexplained,
        "parts": [asdict(p) for p in c.parts],
        "chapters": [_chapter_head(ch) for ch in c.chapters],
    }


def course_chapter_view(
    code_map: CodeMap,
    chapter_id: str,
    read: Callable[[str], str] | None = None,
    reader: ScopeReader | None = None,
) -> dict[str, Any]:
    """教科書の 1 章（ステップと項目）。無い章は KeyError。

    read と reader があれば、ステップに分かれ道と出口の行を添える（Issue #144）。
    """
    c = course(code_map)
    ch = next((x for x in c.chapters if x.id == chapter_id), None)
    if ch is None:
        raise KeyError(chapter_id)
    outlined = read is not None and reader is not None
    steps = (
        chapter_outline(ch, read, reader)
        if read is not None and reader is not None
        else [asdict(s) for s in ch.steps]
    )
    return {
        **_chapter_head(ch),
        "steps": steps,
        "items": [asdict(i) for i in ch.items],
        # 章の終わりの確認の問題。正解の番号も返す（画面は選ぶまで隠す。Issue #224）
        "checks": chapter_checks(ch, c, steps if outlined else None),
    }
