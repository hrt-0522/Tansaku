"""読み方のガイド（Issue #97）で見せる事実。どれも地図から決まった手順で作る。

- フォルダの木：アーキテクチャを推測する段で、構造と大きさを見せる
- モジュールの札：責務を言葉にする段で、定義・呼ぶ先・呼ぶ元を見せる
- ソースの行：地図にあるファイルだけを読む。LLM には送らない
"""

from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from tansaku.application.ports import SourceFiles
from tansaku.application.usecases.architecture import UNCLASSIFIED, module_layers, module_of
from tansaku.application.usecases.roadmap import is_aside_module
from tansaku.domain.map import CodeMap, EdgeKind, EdgeStatus, NodeKind, Origin

MAX_LINES = 400
_USE_KINDS = frozenset({EdgeKind.CALLS, EdgeKind.DEPENDS, EdgeKind.REFERENCES})


class NotInMap(KeyError):
    """地図に無いファイル。読まない。"""


def _folder(path: str) -> str:
    return path.rsplit("/", 1)[0] + "/" if "/" in path else "./"


def tree(code_map: CodeMap) -> list[dict[str, Any]]:
    """本体（テスト・見本・スパイクのほか）のフォルダの木。上から深さ順に並べる。"""
    by_id = {n.id: n for n in code_map.nodes}
    layer_of = module_layers(code_map)
    files: dict[str, int] = defaultdict(int)
    funcs: dict[str, int] = defaultdict(int)
    classes: dict[str, int] = defaultdict(int)
    layers: dict[str, Counter[str]] = defaultdict(Counter)
    for n in code_map.nodes:
        mod = n.id if n.kind is NodeKind.MODULE else module_of(n.id, by_id)
        mod_path = by_id[mod].path if mod in by_id else n.path
        if is_aside_module(mod, mod_path):
            continue
        folder = _folder(n.path)
        if n.kind is NodeKind.MODULE:
            files[folder] += 1
            layers[folder][layer_of.get(n.id, UNCLASSIFIED)] += 1
        elif n.kind is NodeKind.FUNCTION:
            funcs[folder] += 1
        elif n.kind is NodeKind.CLASS:
            classes[folder] += 1
    folders = set(files)
    # 途中のフォルダ（ファイルが直に無い）も木に入れる
    for f in list(folders):
        parts = f.rstrip("/").split("/")
        for i in range(1, len(parts)):
            folders.add("/".join(parts[:i]) + "/")
    out = []
    for f in sorted(folders):
        inside = [g for g in folders if g.startswith(f)] if f != "./" else [f]
        layer = layers[f].most_common(1)[0][0] if layers[f] else None
        out.append(
            {
                "path": f,
                "depth": 0 if f == "./" else f.count("/") - 1,
                "files": files.get(f, 0),
                "functions": funcs.get(f, 0),
                "classes": classes.get(f, 0),
                "all_files": sum(files.get(g, 0) for g in inside),
                "all_functions": sum(funcs.get(g, 0) for g in inside),
                "layer": layer,
            }
        )
    return out


def module_card(code_map: CodeMap, module_id: str) -> dict[str, Any]:
    """モジュールの札。地図に無ければ KeyError。"""
    by_id = {n.id: n for n in code_map.nodes}
    mod = by_id.get(module_id)
    if mod is None or mod.kind is not NodeKind.MODULE:
        raise KeyError(module_id)
    layer_of = module_layers(code_map)
    callers: Counter[str] = Counter()
    uses: Counter[str] = Counter()
    used_by: Counter[str] = Counter()
    externals: Counter[str] = Counter()
    for e in code_map.edges:
        if e.kind not in _USE_KINDS or e.origin is not Origin.PROGRAM:
            continue
        src_mod = module_of(e.src, by_id)
        if e.status is EdgeStatus.EXTERNAL and src_mod == module_id and e.target:
            externals[e.target.split(".")[0]] += 1
            continue
        if e.status is not EdgeStatus.RESOLVED or e.dst is None or e.dst not in by_id:
            continue
        dst_mod = module_of(e.dst, by_id)
        if dst_mod == module_id and src_mod != module_id:
            used_by[src_mod] += 1
            callers[e.dst] += 1
        elif src_mod == module_id and dst_mod != module_id:
            uses[dst_mod] += 1
    defs = [
        {
            "id": n.id,
            "kind": str(n.kind),
            "name": n.name,
            "line": n.line_start,
            "line_end": n.line_end,
            "methods": sum(1 for c in code_map.nodes if c.parent == n.id),
            "callers": callers[n.id],
        }
        for n in sorted(code_map.nodes, key=lambda x: x.line_start)
        if n.parent == module_id and n.kind in (NodeKind.FUNCTION, NodeKind.CLASS)
    ]
    entries = [e.node_id for e in code_map.entry_points if module_of(e.node_id, by_id) == module_id]

    def mods(c: Counter[str]) -> list[dict[str, Any]]:
        return [
            {"module": m, "layer": layer_of.get(m, UNCLASSIFIED), "edges": k}
            for m, k in sorted(c.items(), key=lambda x: (-x[1], x[0]))
        ]

    return {
        "id": module_id,
        "file": mod.path,
        "line_end": mod.line_end,
        "layer": layer_of.get(module_id, UNCLASSIFIED),
        "defs": defs,
        "entries": sorted(set(entries)),
        "uses": mods(uses),
        "used_by": mods(used_by),
        "externals": [{"package": p, "calls": k} for p, k in externals.most_common()],
    }


def source_lines(
    code_map: CodeMap,
    root: Path,
    files: SourceFiles,
    file: str,
    *,
    start: int = 1,
    end: int | None = None,
) -> dict[str, Any]:
    """地図にあるファイルの行（1 から数える。end を含む）。一度に MAX_LINES 行まで。"""
    if file not in {n.path for n in code_map.nodes}:
        raise NotInMap(file)
    lines = files.read_text(root, file).splitlines()
    total = len(lines)
    first = min(max(1, start), max(total, 1))
    last = min(total, end if end is not None else total, first + MAX_LINES - 1)
    return {
        "file": file,
        "start": first,
        "end": last,
        "total": total,
        "lines": lines[first - 1 : last],
    }
