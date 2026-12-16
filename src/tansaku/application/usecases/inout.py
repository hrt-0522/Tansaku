"""入口の入出力と依存（FR-IO-01・02）。地図だけから数えて出す。LLM は使わない。

- 受け取るもの：本文の形（DEPENDS・reason="body"）と依存の注入（DEPENDS）。注入の先の注入もたどる
- 頼る中のモジュール：入口から届く関数を、入っているモジュールごとに数える（層も付ける）
- 外のライブラリ：届く関数から出る外のつながりを、指す名前の一番上でまとめる
- 結べないつながりは数を返す（黙って落とさない）

- 入口自身に書かれた戻り値の型注釈・response_model・raise を行順に出す
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass

from tansaku.application.usecases.architecture import LAYERS, module_layers, module_of
from tansaku.domain.map import CodeMap, Edge, EdgeKind, EdgeStatus, Node
from tansaku.domain.reach import reach

_WALK = frozenset({EdgeKind.CALLS, EdgeKind.DEPENDS, EdgeKind.REFERENCES})
UNKNOWN = "?"  # 外のつながりの指す名前が分からない（古い地図など）


@dataclass(frozen=True)
class Received:
    kind: str  # body / depends
    id: str | None  # 結べないときは None
    raw: str | None
    depth: int  # 入口から何段目の注入か
    status: str
    line: int


@dataclass(frozen=True)
class ModuleUse:
    module: str
    layer: str
    functions: int  # 入口から届く、このモジュールの点の数


@dataclass(frozen=True)
class ExternalUse:
    package: str
    calls: int
    names: list[str]


@dataclass(frozen=True)
class EntryIO:
    entry: str
    receives: list[Received]
    modules: list[ModuleUse]
    externals: list[ExternalUse]
    unresolved: int
    outputs: list[Edge]


def entry_io(code_map: CodeMap, entry: str) -> EntryIO:
    """入口の入出力と依存。入口が地図に無ければ KeyError。"""
    by_id = {n.id: n for n in code_map.nodes}
    if entry not in by_id:
        raise KeyError(entry)
    out: dict[str, list[Edge]] = defaultdict(list)
    for e in code_map.edges:
        out[e.src].append(e)
    reached = reach(code_map, [entry], _WALK)
    return EntryIO(
        entry=entry,
        receives=_receives(out, entry),
        outputs=sorted(
            (
                e
                for e in out[entry]
                if e.kind in (EdgeKind.RETURNS, EdgeKind.RESPONSE_MODEL, EdgeKind.RAISES) and e.raw
            ),
            key=lambda e: e.line,
        ),
        modules=_modules(code_map, reached, by_id),
        externals=_externals(out, reached),
        unresolved=sum(
            1
            for src in reached
            for e in out[src]
            if e.kind in _WALK and e.status is EdgeStatus.UNRESOLVED
        ),
    )


def _receives(out: dict[str, list[Edge]], entry: str) -> list[Received]:
    got: list[Received] = []
    seen = {entry}
    queue: deque[tuple[str, int]] = deque([(entry, 1)])
    while queue:
        src, depth = queue.popleft()
        for e in out[src]:
            if e.kind is not EdgeKind.DEPENDS or e.reason == "dunder":
                continue
            kind = "body" if e.reason == "body" else "depends"
            got.append(Received(kind, e.dst, e.raw, depth, str(e.status), e.line))
            if e.dst is not None and e.dst not in seen and kind == "depends":
                seen.add(e.dst)
                queue.append((e.dst, depth + 1))
    order = {"body": 0, "depends": 1}
    return sorted(got, key=lambda r: (r.depth, order[r.kind], r.id is None, r.line))


def _modules(code_map: CodeMap, reached: dict[str, int], by_id: dict[str, Node]) -> list[ModuleUse]:
    layer_of = module_layers(code_map)
    count: dict[str, int] = defaultdict(int)
    first: dict[str, int] = {}
    for node_id, depth in reached.items():
        mod = module_of(node_id, by_id)
        count[mod] += 1
        first[mod] = min(first.get(mod, depth), depth)
    rank = {layer[0]: i for i, layer in enumerate(LAYERS)}
    mods = sorted(count, key=lambda m: (first[m], rank.get(layer_of.get(m, ""), len(rank)), m))
    return [ModuleUse(m, layer_of.get(m, "unclassified"), count[m]) for m in mods]


def _externals(out: dict[str, list[Edge]], reached: dict[str, int]) -> list[ExternalUse]:
    calls: dict[str, int] = defaultdict(int)
    names: dict[str, set[str]] = defaultdict(set)
    for src in reached:
        for e in out[src]:
            if e.kind not in _WALK or e.status is not EdgeStatus.EXTERNAL:
                continue
            pkg = e.target.split(".", 1)[0] if e.target else UNKNOWN
            calls[pkg] += 1
            names[pkg].add(e.target or e.raw or "")
    pkgs = sorted(calls, key=lambda p: (p == UNKNOWN, p == "builtins", -calls[p], p))
    return [ExternalUse(p, calls[p], sorted(names[p])) for p in pkgs]
