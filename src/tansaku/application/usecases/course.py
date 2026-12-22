"""案内役のユースケース：ロードマップの教科書（章立て。Issue #139・ADR 0049）。

「このロードマップをたどれば、コードの一挙手一投足が分かる」ための骨組みを、地図から決まった手順で作る。
LLM は使わない（各ステップの説明の文と機能の名前は、後で裏のエージェントが書き、印を付ける）。

章の並び（docs/design/course.md）：
- intro：これは何か（機能の一覧）
- architecture：全体の作り（層とモジュール）
- data：大事なデータ（機能の章で使われるデータ型）
- f1, f2, …：機能ごとの章。入口から呼ばれる順に 1 ステップずつ（ウォークスルー）。小さい流れから
- shared：付録 共通の部品
- gaps：付録 たどれないところ

抜けを出さない：候補の入口から届く関数は、どれかの機能の章か共通の部品の付録で、必ず 1 回は説明される。
"""

from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict, defaultdict
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from typing import Any

from tansaku.application.ports import ScopeReader
from tansaku.application.usecases import architecture
from tansaku.application.usecases.audit import unreachable_functions
from tansaku.application.usecases.flow import FLOW_KINDS
from tansaku.application.usecases.roadmap import course_candidates, is_aside_module
from tansaku.domain.map import (
    ClassShape,
    CodeMap,
    Edge,
    EdgeStatus,
    EntryPoint,
    Node,
    NodeKind,
    Origin,
)
from tansaku.languages.python.scope import Block, FunctionScope

DATA_LIMIT = 7

# ステップの状態
EXPLAIN = "explain"  # この章で説明する
EXPLAINED = "explained"  # 前の章で説明済み（ref の章）。中は開かない
SHARED = "shared"  # 共通の部品（付録で説明）。中は開かない
REPEAT = "repeat"  # この章の中で、前に通った点へ戻る（ぐるりと回る呼び出し）


@dataclass(frozen=True)
class Outside:
    """地図の中で結び先の無い呼び出し（外のライブラリか、結べないもの）。"""

    raw: str
    status: str
    line: int
    target: str | None = None
    reason: str | None = None


@dataclass(frozen=True)
class Step:
    order: int
    node_id: str
    kind: str  # function・class・module
    depth: int  # 入口が 0
    via: str | None  # 呼ぶ側の点
    call_line: int  # 呼ぶ側の、呼び出しの行
    file: str
    line: int
    line_end: int
    status: str
    ref: str | None = None  # 説明している章
    outside: list[Outside] = field(default_factory=list)
    edge: str | None = None  # 呼ばれ方（calls・depends・references）。入口は None


@dataclass(frozen=True)
class Item:
    """ステップでない章の項目（機能・層・クラス・共通の部品・結べない呼び出し）。"""

    order: int
    node_id: str
    label: str
    file: str = ""
    line: int = 0
    metrics: dict[str, int] = field(default_factory=dict)
    members: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Chapter:
    id: str
    order: int
    kind: str  # intro・architecture・data・feature・shared・gaps
    title: str
    part: str | None = None  # 機能の章：機能の id
    entry: str | None = None  # 機能の章：入口の点
    steps: list[Step] = field(default_factory=list)
    items: list[Item] = field(default_factory=list)
    metrics: dict[str, int] = field(default_factory=dict)
    # 機能の章：この章で読む入口（DB の移行はバージョンごとに 2 つ）
    entries: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Part:
    """機能（部）。章を持たない機能もある（どの入口も、前の章で説明済みのものだけを通る）。"""

    id: str
    name: str
    named_by: str
    chapters: list[str]
    same_shape: list[str]  # 新しく説明する関数の無い入口（同じ形で読める）


@dataclass(frozen=True)
class Course:
    functions: int
    reachable: int
    explained: int
    unexplained: list[str]
    parts: list[Part]
    chapters: list[Chapter]

    def chapter(self, chapter_id: str) -> Chapter:
        return next(c for c in self.chapters if c.id == chapter_id)


# 製品の機能より後ろに回す入口（DB の移行は 1 本ずつ小さく、先に並ぶと本筋が見えない）
LATER_FRAMEWORKS = frozenset({"alembic"})

# 入口の層（Issue #223）。外から呼ばれる受け口を先に、起動の入口、そのほか（公開 API・検査など）の順
_ENTRY_TIER = {"route": 0, "command": 0, "script": 1, "main": 1}
_OTHER_TIER = 2


def entry_tier(ep: EntryPoint) -> int:
    """機能の章を並べる段。小さいほど先。DB の移行は 3（いちばん後ろ）。"""
    if ep.framework in LATER_FRAMEWORKS:
        return 3
    return _ENTRY_TIER.get(ep.kind, _OTHER_TIER)


def _entry_title(ep: EntryPoint, node_id: str) -> str:
    if ep.framework in LATER_FRAMEWORKS and ep.kind == "migration":
        return f"{ep.kind} {node_id.split('.')[-2]}"  # バージョンの名前（upgrade と downgrade を 1 章に）
    if ep.framework == "rust":
        return f"{ep.kind} {node_id.removeprefix('rust:')}"
    if ep.framework == "go":
        return f"{ep.kind} {node_id.removeprefix('go:')}"
    if ep.framework == "typescript":
        return f"{ep.kind} {node_id.removeprefix('ts:')}"
    if ep.method or ep.path:
        return " ".join(x for x in (ep.method, ep.path) if x)
    return f"{ep.kind} {'.'.join(node_id.split('.')[-2:])}"


class _Walker:
    def __init__(self, code_map: CodeMap) -> None:
        self.nodes = {n.id: n for n in code_map.nodes}
        self.out: dict[str, list[Edge]] = defaultdict(list)
        self.outside: dict[str, list[Outside]] = defaultdict(list)
        for e in code_map.edges:
            if e.kind not in FLOW_KINDS or e.origin is Origin.LLM or e.src not in self.nodes:
                continue
            if e.dst is None:
                if e.status in (EdgeStatus.EXTERNAL, EdgeStatus.UNRESOLVED):
                    self.outside[e.src].append(
                        Outside(e.raw or e.target or "", e.status.value, e.line, e.target, e.reason)
                    )
                continue
            if e.dst in self.nodes:
                self.out[e.src].append(e)
        for edges in self.out.values():
            edges.sort(key=lambda e: (e.line, e.dst or "", e.kind.value))
        for outs in self.outside.values():
            outs.sort(key=lambda o: (o.line, o.raw))

    def leads_to_function(self, start: str) -> bool:
        """start から、ほかの関数へ届くか。"""
        seen = {start}
        todo = [start]
        while todo:
            for e in self.out[todo.pop()]:
                dst = e.dst
                if dst is None or dst in seen:
                    continue
                if self.nodes[dst].kind is NodeKind.FUNCTION:
                    return True
                seen.add(dst)
                todo.append(dst)
        return False

    def walk(
        self, entry: str, chapter_id: str, explained_in: dict[str, str], shared: set[str]
    ) -> list[Step]:
        steps: list[Step] = []
        seen: set[str] = set()
        # 深さ優先で、呼ばれる順（行の順）に。積む順は逆にする
        stack: list[tuple[str, int, str | None, int, str | None]] = [(entry, 0, None, 0, None)]
        while stack:
            nid, depth, via, call_line, edge = stack.pop()
            node = self.nodes[nid]
            if nid in seen:
                status, ref = REPEAT, chapter_id
            elif nid in shared:
                status, ref = SHARED, "shared"
            elif nid in explained_in:
                status, ref = EXPLAINED, explained_in[nid]
            else:
                status, ref = EXPLAIN, None
            steps.append(
                Step(
                    len(steps) + 1,
                    nid,
                    node.kind.value,
                    depth,
                    via,
                    call_line,
                    node.path,
                    node.line_start,
                    node.line_end,
                    status,
                    ref,
                    list(self.outside[nid]) if status == EXPLAIN else [],
                    edge,
                )
            )
            if status != EXPLAIN:
                continue
            seen.add(nid)
            explained_in[nid] = chapter_id
            children: list[tuple[str, int, str | None, int, str | None]] = []
            once: set[str] = set()
            for e in self.out[nid]:
                assert e.dst is not None
                if e.dst == nid or e.dst in once:
                    continue
                once.add(e.dst)
                children.append((e.dst, depth + 1, nid, e.line, e.kind.value))
            stack.extend(reversed(children))
        return steps


_COURSES_MAX = 8
_courses: OrderedDict[int, tuple[CodeMap, tuple[Any, ...], Course]] = OrderedDict()
_courses_lock = threading.Lock()


def snapshot(code_map: CodeMap) -> tuple[Any, ...]:
    """地図の中身の写し。同じ物が並んでいれば等しい（中身を入れ替えたかを安く見分ける）。"""
    return (tuple(code_map.nodes), tuple(code_map.edges), tuple(code_map.entry_points))


def course(code_map: CodeMap) -> Course:
    """地図から教科書を組み立てる。同じ地図なら前に組み立てたものを返す（Issue #218）。"""
    snap = snapshot(code_map)
    with _courses_lock:
        hit = _courses.get(id(code_map))
        if hit is not None and hit[0] is code_map and hit[1] == snap:
            _courses.move_to_end(id(code_map))
            return hit[2]
    got = _build(code_map)
    with _courses_lock:
        _courses[id(code_map)] = (code_map, snap, got)
        while len(_courses) > _COURSES_MAX:
            _courses.popitem(last=False)
    return got


@dataclass
class SelectedMap(CodeMap):
    """生成範囲を変えても既読・しおりの章 ID は元の入口に結び付ける。"""

    chapter_ids: dict[str, str] = field(default_factory=dict)


def _build(code_map: CodeMap) -> Course:
    by_id = {n.id: n for n in code_map.nodes}
    cand, ranked = course_candidates(code_map)
    reachable = cand.reachable
    walker = _Walker(code_map)
    # 共通の部品は中を開かないので、中から別の関数へ届くもの（関数を値で渡すなど）は入れない
    shared_order = [f for f in ranked if not walker.leads_to_function(f)]
    shared = set(shared_order)
    feats = architecture.features(code_map)
    feature_of = {e: f for f in feats for e in f.entries}

    # 機能ごとに入口を集め、届く関数の少ない順に。機能は一番小さい入口の順
    by_feature: dict[str, list[str]] = defaultdict(list)
    for nid in cand.by_node:
        f = feature_of.get(nid)
        by_feature[f.id if f else f"entry:{nid}"].append(nid)
    for entries in by_feature.values():
        entries.sort(key=lambda n: (len(cand.reaches[n]), n))
    framework = {f.id: f.framework for f in feats}
    part_order = sorted(
        by_feature,
        key=lambda p: (
            min(entry_tier(cand.by_node[n]) for n in by_feature[p]),
            # 移行の中では、移行を流す仕組み（env）を先に読む。バージョンの章はそのあと
            cand.by_node[by_feature[p][0]].kind == "migration",
            len(cand.reaches[by_feature[p][0]]),
            p,
        ),
    )

    explained_in: dict[str, str] = {}
    feature_chapters: list[Chapter] = []
    parts: list[Part] = []
    base = 3  # intro・architecture・data のあと
    feats_by_id = {f.id: f for f in feats}
    for pid in part_order:
        chapter_ids: list[str] = []
        same: list[str] = []
        version_of: dict[str, int] = {}  # DB の移行のバージョン（モジュール）→ その章の位置
        entries = by_feature[pid]
        if framework.get(pid) in LATER_FRAMEWORKS:
            # バージョンごとに upgrade を先に、downgrade を続けて 1 章にする
            entries = sorted(
                entries, key=lambda n: (n.rsplit(".", 1)[0], n.rsplit(".", 1)[-1] != "upgrade")
            )
        for nid in entries:
            ep = cand.by_node[nid]
            migration = ep.framework in LATER_FRAMEWORKS and ep.kind == "migration"
            version = nid.rsplit(".", 1)[0] if migration else None
            if version is not None and version in version_of:
                at = version_of[version]
                ch = feature_chapters[at]
                more = walker.walk(nid, ch.id, explained_in, shared)
                more = [replace(s, order=s.order + len(ch.steps)) for s in more]
                added = sum(
                    1
                    for s in more
                    if s.status == EXPLAIN and by_id[s.node_id].kind is NodeKind.FUNCTION
                )
                feature_chapters[at] = replace(
                    ch,
                    steps=ch.steps + more,
                    entries=[*ch.entries, nid],
                    metrics={
                        "new": ch.metrics["new"] + added,
                        "reach": ch.metrics["reach"] + len(cand.reaches[nid]),
                    },
                )
                continue
            cid = f"f{len(feature_chapters) + 1}"
            if isinstance(code_map, SelectedMap):
                cid = (
                    code_map.chapter_ids.get(nid)
                    or "entry-" + hashlib.sha256(nid.encode()).hexdigest()[:16]
                )
            before = set(explained_in)
            steps = walker.walk(nid, cid, explained_in, shared)
            new = [
                s
                for s in steps
                if s.status == EXPLAIN and by_id[s.node_id].kind is NodeKind.FUNCTION
            ]
            if not new:
                for k in set(explained_in) - before:
                    del explained_in[k]
                same.append(nid)
                continue
            if version is not None:
                version_of[version] = len(feature_chapters)
            feature_chapters.append(
                Chapter(
                    cid,
                    base + len(feature_chapters),
                    "feature",
                    _entry_title(ep, nid),
                    pid,
                    nid,
                    steps,
                    metrics={"new": len(new), "reach": len(cand.reaches[nid])},
                    entries=[nid],
                )
            )
            chapter_ids.append(cid)
        f = feats_by_id.get(pid)
        parts.append(
            Part(
                pid,
                f.name if f else by_id[by_feature[pid][0]].name,
                f.named_by if f else "program",
                chapter_ids,
                same,
            )
        )

    shared_reached = [s for s in shared_order if s in reachable]
    explained = {
        n for n in explained_in if n in by_id and by_id[n].kind is NodeKind.FUNCTION
    } | set(shared_reached)
    unexplained = sorted(reachable - explained)

    n_after = base + len(feature_chapters)
    chapters = [
        _intro(parts, cand.by_node),
        _architecture(code_map),
        _data(feature_chapters, by_id),
        *feature_chapters,
        _shared(shared_reached, by_id, explained_in, feature_chapters, n_after),
        _gaps(code_map, feature_chapters, n_after + 1),
    ]
    return Course(
        functions=sum(1 for n in code_map.nodes if n.kind is NodeKind.FUNCTION),
        reachable=len(reachable),
        explained=len(explained & reachable),
        unexplained=unexplained,
        parts=parts,
        chapters=chapters,
    )


def _intro(parts: list[Part], by_node: dict[str, EntryPoint]) -> Chapter:
    items = [
        Item(
            i,
            p.id,
            p.name,
            metrics={
                "entries": len(p.chapters) + len(p.same_shape),
                "chapters": len(p.chapters),
            },
            members=p.chapters,
        )
        for i, p in enumerate(parts, start=1)
    ]
    return Chapter(
        "intro", 0, "intro", "これは何か", items=items, metrics={"entries": len(by_node)}
    )


def _architecture(code_map: CodeMap) -> Chapter:
    paths = {n.id: n.path for n in code_map.nodes}
    view = architecture.layers(code_map)
    items: list[Item] = []
    for layer in view.layers:
        mods = [m for m in layer.modules if not is_aside_module(m, paths.get(m, ""))]
        if not mods:
            continue
        items.append(
            Item(
                len(items) + 1, layer.id, layer.title, metrics={"modules": len(mods)}, members=mods
            )
        )
    return Chapter(
        "architecture",
        1,
        "architecture",
        "全体の作り",
        items=items,
        metrics={"violations": len(view.violations)},
    )


def _data(feature_chapters: list[Chapter], by_id: dict[str, Node]) -> Chapter:
    used: dict[str, set[str]] = defaultdict(set)
    for ch in feature_chapters:
        for s in ch.steps:
            node = by_id[s.node_id]
            if node.kind is NodeKind.CLASS:
                used[node.id].add(ch.id)
            # コンストラクタなどの呼び出しは、クラスを経ずメソッドに直接結ばれる。
            elif node.kind is NodeKind.FUNCTION and node.parent in by_id:
                owner = by_id[node.parent]
                if owner.kind is NodeKind.CLASS and owner.class_shape is not ClassShape.UNKNOWN:
                    used[owner.id].add(ch.id)

    priority = {
        ClassShape.DECLARED_FIELDS: 0,
        ClassShape.INSTANCE_FIELDS: 1,
        ClassShape.UNKNOWN: 2,
        ClassShape.EXCEPTION: 3,
    }
    ranked = sorted(used, key=lambda cid: (priority[by_id[cid].class_shape], -len(used[cid]), cid))
    items = [
        Item(
            i,
            cid,
            by_id[cid].name,
            by_id[cid].path,
            by_id[cid].line_start,
            {"chapters": len(used[cid])},
            sorted(used[cid], key=lambda x: int(x[1:])),
        )
        for i, cid in enumerate(ranked[:DATA_LIMIT], start=1)
    ]
    return Chapter(
        "data",
        2,
        "data",
        "大事なデータ",
        items=items,
        metrics={"omitted": max(0, len(ranked) - DATA_LIMIT)},
    )


def _shared(
    shared: list[str],
    by_id: dict[str, Node],
    explained_in: dict[str, str],
    feature_chapters: list[Chapter],
    order: int,
) -> Chapter:
    seen_in: dict[str, list[str]] = defaultdict(list)
    for ch in feature_chapters:
        for s in ch.steps:
            if s.status == SHARED and ch.id not in seen_in[s.node_id]:
                seen_in[s.node_id].append(ch.id)
    items = [
        Item(
            i,
            f,
            by_id[f].name,
            by_id[f].path,
            by_id[f].line_start,
            {"chapters": len(seen_in[f])},
            seen_in[f],
        )
        for i, f in enumerate(shared, start=1)
    ]
    return Chapter("shared", order, "shared", "付録：共通の部品", items=items)


def _gaps(code_map: CodeMap, feature_chapters: list[Chapter], order: int) -> Chapter:
    items: list[Item] = []
    for ch in feature_chapters:
        for s in ch.steps:
            for o in s.outside:
                if o.status != EdgeStatus.UNRESOLVED.value:
                    continue
                items.append(
                    Item(
                        len(items) + 1,
                        s.node_id,
                        o.raw,
                        s.file,
                        o.line,
                        {"chapter": ch.order},
                        [o.reason or ""],
                    )
                )
    return Chapter(
        "gaps",
        order,
        "gaps",
        "付録：たどれないところ",
        items=items,
        metrics={"unresolved": len(items), "unreachable": len(unreachable_functions(code_map))},
    )


def _innermost(blocks: list[Block], line: int) -> Block | None:
    inside = [b for b in blocks if b.line <= line <= b.line_end]
    return max(inside, key=lambda b: (b.depth, b.line)) if inside else None


def chapter_outline(
    chapter: Chapter, read: Callable[[str], str], reader: ScopeReader
) -> list[dict[str, Any]]:
    """章のステップに、関数の中の分かれ道と出口の行（Issue #144）を添えて返す。

    - この章で説明する関数のステップ：blocks（分かれ道）・exits（return・raise・yield）
    - 呼ばれたステップ：branch（呼ぶ側の、呼び出しの行を含む一番内側の分かれ道。無ければ None）
    ソースが読めない・関数が見つからないときは、そのステップに blocks を付けない。
    """
    texts: dict[str, str | None] = {}
    scopes: dict[str, FunctionScope] = {}

    def text(path: str) -> str | None:
        if path not in texts:
            try:
                texts[path] = read(path)
            except (OSError, KeyError):
                texts[path] = None
        return texts[path]

    out: list[dict[str, Any]] = []
    for s in chapter.steps:
        row = asdict(s)
        if s.status in (EXPLAIN, EXPLAINED, SHARED) and s.kind == NodeKind.FUNCTION.value:
            src = text(s.file)
            scope = (
                reader.inside(
                    src,
                    s.line,
                    s.line_end,
                    path=s.file,
                    name=s.node_id.rsplit(".", 1)[-1].split("@")[0],
                )
                if src is not None
                else None
            )
            if isinstance(scope, FunctionScope):
                # ほかの章で説明した関数にも出口を添える（中身を一言で振り返れるように。Issue #182）
                row["exits"] = [asdict(x) for x in scope.exits]
                if s.status == EXPLAIN:
                    scopes[s.node_id] = scope
                    row["blocks"] = [asdict(b) for b in scope.blocks]
        if s.via is not None:
            parent = scopes.get(s.via)
            b = _innermost(parent.blocks, s.call_line) if parent else None
            row["branch"] = {"kind": b.kind, "line": b.line, "label": b.label} if b else None
        out.append(row)
    return out
