"""案内役のユースケース：読み方のロードマップ（要件定義書 7.13・ADR 0031）。

何から・どの順で・どの粒度で読むかを、コードの地図の数字から決まった手順で選ぶ。LLM は使わない。
どの段も上限で絞り、絞った数は omitted に残す（黙って落とさない）。

段の並びは、コードを読むときの人の分かり方に合わせる（docs/design/roadmap.md）。
1. 全体の形（上から読む：まず大きなまとまりで見当を付ける）
2. 代表の入口（機能ごとの流れ。小さい流れから読み、少しずつ広げる）
3. 中核のモジュール（多くの機能が通るところ）
4. 共通の部品（多くから呼ばれる末端の関数。中に入らず名前で読む）
5. 確かめる（代表の入口に届くテスト。使い方の見本で、分かったかを確かめる）
"""

from __future__ import annotations

import re
from collections import defaultdict, deque
from dataclasses import dataclass, field

from tansaku.application.usecases.flow import FLOW_KINDS
from tansaku.domain.map import CodeMap, EdgeKind, EntryPoint, Node, NodeKind, Origin

TEST_FRAMEWORKS = frozenset({"pytest"})
# テストと使い方の見本のフォルダ。中核には数えず、確かめる段で使う
TEST_PARTS = frozenset({"tests", "test", "conftest"})
EXAMPLE_PARTS = frozenset(
    {"docs", "docs_src", "examples", "example", "samples", "demo", "demos", "spikes", "spike"}
)
SHARED_MIN_CALLERS = 2


@dataclass(frozen=True)
class Limits:
    """段ごとに出す数の上限。人が一度に持てる量は少ないので、どれも小さくする。"""

    groups: int = 7
    entries: int = 5
    core: int = 5
    shared: int = 7
    tests_per_entry: int = 1


@dataclass(frozen=True)
class RoadmapItem:
    order: int
    node_id: str
    label: str
    file: str
    line: int
    metrics: dict[str, int] = field(default_factory=dict)
    target: str | None = None  # 確かめる段：このテストが届く代表の入口


@dataclass(frozen=True)
class RoadmapStep:
    id: str
    order: int
    title: str
    why: str
    how: str
    items: list[RoadmapItem]
    omitted: int


@dataclass(frozen=True)
class Roadmap:
    functions: int  # 地図の関数の数（テストを含む）
    reachable: int  # 入口（候補）から届く関数の数
    covered: int  # 代表の入口から届く関数の数
    steps: list[RoadmapStep]

    def step(self, step_id: str) -> RoadmapStep:
        return next(s for s in self.steps if s.id == step_id)


class _Graph:
    """道筋を数えるための、地図の引き直し。LLM が足したつながりは使わない。"""

    def __init__(self, m: CodeMap) -> None:
        self.nodes = {n.id: n for n in m.nodes}
        self.out: dict[str, set[str]] = defaultdict(set)
        self.inn: dict[str, set[str]] = defaultdict(set)
        self.calls_out: dict[str, set[str]] = defaultdict(set)
        self.callers: dict[str, set[str]] = defaultdict(set)
        for e in m.edges:
            if e.dst is None or e.origin is Origin.LLM or e.kind not in FLOW_KINDS:
                continue
            if e.src not in self.nodes or e.dst not in self.nodes:
                continue
            self.out[e.src].add(e.dst)
            self.inn[e.dst].add(e.src)
            if e.kind is EdgeKind.CALLS and e.src != e.dst:
                self.calls_out[e.src].add(e.dst)
                self.callers[e.dst].add(e.src)
        self._module: dict[str, str | None] = {}

    def module_of(self, node_id: str) -> str | None:
        if node_id in self._module:
            return self._module[node_id]
        seen: list[str] = []
        cur: str | None = node_id
        result: str | None = None
        while cur is not None and cur in self.nodes:
            if cur in self._module:
                result = self._module[cur]
                break
            seen.append(cur)
            node = self.nodes[cur]
            if node.kind is NodeKind.MODULE:
                result = cur
                break
            cur = node.parent
        for s in seen:
            self._module[s] = result
        return result

    def is_aside(self, module_id: str, test_modules: set[str]) -> bool:
        node = self.nodes.get(module_id)
        return _is_test_module(module_id, test_modules, node.path if node else "")

    def is_function(self, node_id: str) -> bool:
        node = self.nodes.get(node_id)
        return node is not None and node.kind is NodeKind.FUNCTION

    def reach_functions(self, start: str) -> set[str]:
        seen = {start}
        queue = deque([start])
        while queue:
            for nxt in self.out[queue.popleft()]:
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        return {s for s in seen if self.is_function(s)}

    def back_distance(self, start: str) -> dict[str, int]:
        dist = {start: 0}
        queue = deque([start])
        while queue:
            cur = queue.popleft()
            for prv in self.inn[cur]:
                if prv not in dist:
                    dist[prv] = dist[cur] + 1
                    queue.append(prv)
        return dist


def _is_test_module(module_id: str, test_modules: set[str], path: str = "") -> bool:
    """テストか使い方の見本・スパイクのモジュールか（名前とファイルの場所の決まりと、テストの入口があるか）。"""
    if module_id in test_modules:
        return True
    # モノレポの名前は「フォルダ/パッケージ.モジュール」。名前に出ないフォルダはファイルの場所で見る
    parts = re.split(r"[./]", module_id) + path.split("/")[:-1]
    return any(
        part in TEST_PARTS or part in EXAMPLE_PARTS or part.startswith("test_") for part in parts
    )


def is_aside_module(module_id: str, path: str = "") -> bool:
    """名前とファイルの場所から、テスト・使い方の見本・スパイクのモジュールか。"""
    return _is_test_module(module_id, set(), path)


NO_LIMITS = Limits(groups=10**9, entries=10**9, core=10**9, shared=10**9, tests_per_entry=10**9)


def _where(g: _Graph, node_id: str) -> tuple[str, int]:
    node = g.nodes.get(node_id)
    return (node.path, node.line_start) if node else ("", 0)


def _entry_label(ep: EntryPoint) -> str:
    return " ".join(x for x in (ep.framework, ep.kind, ep.method, ep.path) if x)


def _common_prefix(names: list[list[str]]) -> int:
    if not names:
        return 0
    k = 0
    shortest = min(len(n) for n in names)
    while k < shortest and all(n[k] == names[0][k] for n in names):
        k += 1
    return k


@dataclass(frozen=True)
class Candidates:
    """候補の入口と、そこから届く関数（ロードマップと教科書で同じものを使う）。"""

    by_node: dict[str, EntryPoint]  # 入口の点 → 入口（同じ点は 1 つ）
    reaches: dict[str, set[str]]  # 入口の点 → 届く関数
    examples: list[EntryPoint]  # テストと見本の入口
    test_modules: set[str]

    @property
    def reachable(self) -> set[str]:
        return set().union(*self.reaches.values()) if self.reaches else set()


def candidates(code_map: CodeMap) -> Candidates:
    return _candidates(code_map, _Graph(code_map))


def shared_functions(code_map: CodeMap) -> list[str]:
    """共通の部品（上限なし）。並びはロードマップの段 4 と同じ。"""
    g = _Graph(code_map)
    c = _candidates(code_map, g)
    _, step = _shared(g, c.reaches, c.reachable, c.test_modules, NO_LIMITS)
    return [i.node_id for i in step.items]


def _candidates(code_map: CodeMap, g: _Graph) -> Candidates:
    test_entries = [e for e in code_map.entry_points if e.framework in TEST_FRAMEWORKS]
    test_modules = {mod for e in test_entries if (mod := g.module_of(e.node_id)) is not None}

    # 候補の入口：テストと見本のほかの入口。無ければテストと見本を入口にする
    def aside(e: EntryPoint) -> bool:
        mod = g.module_of(e.node_id)
        return e.framework in TEST_FRAMEWORKS or (mod is not None and g.is_aside(mod, test_modules))

    by_node: dict[str, EntryPoint] = {}
    prod_entries = [e for e in code_map.entry_points if not aside(e)]
    examples = [e for e in code_map.entry_points if aside(e)]
    for ep in sorted(prod_entries or examples, key=lambda e: (e.node_id, e.framework, e.kind)):
        by_node.setdefault(ep.node_id, ep)
    reaches = {nid: g.reach_functions(nid) for nid in sorted(by_node)}
    return Candidates(by_node, reaches, examples, test_modules)


def roadmap(code_map: CodeMap, limits: Limits | None = None) -> Roadmap:
    lim = limits or Limits()
    g = _Graph(code_map)
    cand = _candidates(code_map, g)
    test_modules = cand.test_modules
    functions = [n for n in code_map.nodes if n.kind is NodeKind.FUNCTION]
    prod_functions = [
        n
        for n in functions
        if (mod := g.module_of(n.id)) is None or not g.is_aside(mod, test_modules)
    ]
    by_node, reaches, examples = cand.by_node, cand.reaches, cand.examples
    reachable = cand.reachable

    steps = [
        _overview(g, prod_functions, test_modules, lim),
    ]
    picked, covered, entries_step = _entries(g, by_node, reaches, lim)
    steps.append(entries_step)
    shared_ids, shared_step = _shared(g, reaches, reachable, test_modules, lim)
    steps.append(_core(g, reaches, shared_ids, test_modules, lim))
    steps.append(shared_step)
    steps.append(_check(g, picked, examples, lim))
    return Roadmap(
        functions=len(functions),
        reachable=len(reachable),
        covered=len(covered),
        steps=steps,
    )


def _overview(
    g: _Graph, prod_functions: list[Node], test_modules: set[str], lim: Limits
) -> RoadmapStep:
    modules = sorted(
        n.id
        for n in g.nodes.values()
        if n.kind is NodeKind.MODULE and not g.is_aside(n.id, test_modules)
    )
    k = _common_prefix([m.split(".") for m in modules])
    funcs: dict[str, int] = defaultdict(int)
    mods: dict[str, set[str]] = defaultdict(set)
    for n in prod_functions:
        mod = g.module_of(n.id)
        if mod is None:
            continue
        group = ".".join(mod.split(".")[: k + 1])
        funcs[group] += 1
        mods[group].add(mod)
    ranked = sorted(funcs, key=lambda grp: (-funcs[grp], grp))
    items = []
    for i, grp in enumerate(ranked[: lim.groups], start=1):
        file, line = _where(g, grp)
        items.append(
            RoadmapItem(
                i,
                grp,
                f"{grp}（関数 {funcs[grp]}・モジュール {len(mods[grp])}）",
                file,
                line,
                {"functions": funcs[grp], "modules": len(mods[grp])},
            )
        )
    return RoadmapStep(
        "overview",
        1,
        "全体の形をつかむ",
        "初めは細部に入らず、大きなまとまりで見当を付けると迷いにくい（上から読む）。",
        "名前と大きさだけを見て、それぞれが何の役かの見当を付ける。まだ中は読まない。",
        items,
        max(0, len(ranked) - lim.groups),
    )


def _entries(
    g: _Graph,
    by_node: dict[str, EntryPoint],
    reaches: dict[str, set[str]],
    lim: Limits,
) -> tuple[list[str], set[str], RoadmapStep]:
    covered: set[str] = set()
    picked: list[tuple[str, int]] = []
    left = set(reaches)
    while left and len(picked) < lim.entries:
        best = min(left, key=lambda nid: (-len(reaches[nid] - covered), nid))
        new = reaches[best] - covered
        if not (new - {best}):
            break
        picked.append((best, len(new)))
        covered |= new
        left.discard(best)
    # 選ばなかった入口（上限を超えた・自分のほかに新しく覆うものが無い）は「ほか」に数える
    ordered = sorted(picked, key=lambda p: (len(reaches[p[0]]), p[0]))
    shown = list(ordered)
    if lim == NO_LIMITS:
        # 全部を見るときは、選ばなかった入口も「新しく覆うもの 0」として後ろに並べる
        chosen = {nid for nid, _ in ordered}
        rest = sorted((n for n in reaches if n not in chosen), key=lambda n: (len(reaches[n]), n))
        shown += [(n, 0) for n in rest]
    items = []
    for i, (nid, gained) in enumerate(shown, start=1):
        file, line = _where(g, nid)
        items.append(
            RoadmapItem(
                i,
                nid,
                f"{_entry_label(by_node[nid])}  {nid}",
                file,
                line,
                {"reach": len(reaches[nid]), "new": gained},
            )
        )
    how = (
        "上から順に、1 つずつ流れをたどる。初めは浅く（tansaku flow <path> <入口> --depth 2）、"
        "分かってきたら深くする。"
        if items
        else "入口が見つからない。地図に入口が無いので、全体の形から大きいモジュールを開いて読む。"
    )
    step = RoadmapStep(
        "entries",
        2,
        "代表の入口から流れを読む",
        "機能の流れ（呼ばれる順）をつかむと、部品をまとまりとして覚えられる。"
        "小さい流れから広げると、一度に持つ量が少なくて済む。",
        how,
        items,
        len(reaches) - len(shown),
    )
    return [nid for nid, _ in ordered], covered, step


def _shared(
    g: _Graph,
    reaches: dict[str, set[str]],
    reachable: set[str],
    test_modules: set[str],
    lim: Limits,
) -> tuple[set[str], RoadmapStep]:
    entry_count: dict[str, int] = defaultdict(int)
    for funcs in reaches.values():
        for f in funcs:
            entry_count[f] += 1
    shared = sorted(
        (
            f
            for f in reachable
            if len(g.callers[f]) >= SHARED_MIN_CALLERS
            and not any(g.is_function(c) for c in g.calls_out[f])
            and not ((mod := g.module_of(f)) is not None and g.is_aside(mod, test_modules))
        ),
        key=lambda f: (-len(g.callers[f]), -entry_count[f], f),
    )
    items = []
    for i, f in enumerate(shared[: lim.shared], start=1):
        file, line = _where(g, f)
        items.append(
            RoadmapItem(
                i,
                f,
                f"{f}（呼ぶ関数 {len(g.callers[f])}・届く入口 {entry_count[f]}）",
                file,
                line,
                {"callers": len(g.callers[f]), "entries": entry_count[f]},
            )
        )
    step = RoadmapStep(
        "shared",
        4,
        "共通の部品は名前で読む",
        "多くの流れに出てくる末端の関数は、中まで読むと流れを見失う。"
        "名前を目印にして、何をするかだけ覚える。",
        "流れの中で出会ったら、中に入らず、名前と引数だけ見て先へ進む。",
        items,
        max(0, len(shared) - lim.shared),
    )
    return set(shared), step


def _core(
    g: _Graph,
    reaches: dict[str, set[str]],
    shared: set[str],
    test_modules: set[str],
    lim: Limits,
) -> RoadmapStep:
    entries: dict[str, int] = defaultdict(int)
    funcs: dict[str, set[str]] = defaultdict(set)
    for fs in reaches.values():
        touched: set[str] = set()
        for f in fs:
            if f in shared:
                continue
            mod = g.module_of(f)
            if mod is None or g.is_aside(mod, test_modules):
                continue
            funcs[mod].add(f)
            touched.add(mod)
        for mod in touched:
            entries[mod] += 1
    ranked = sorted(entries, key=lambda mod: (-entries[mod], -len(funcs[mod]), mod))
    items = []
    for i, mod in enumerate(ranked[: lim.core], start=1):
        file, line = _where(g, mod)
        items.append(
            RoadmapItem(
                i,
                mod,
                f"{mod}（届く入口 {entries[mod]}・通る関数 {len(funcs[mod])}）",
                file,
                line,
                {"entries": entries[mod], "functions": len(funcs[mod])},
            )
        )
    return RoadmapStep(
        "core",
        3,
        "中核のモジュールを読む",
        "多くの機能が通るところは、リポジトリの考え方が集まっている。"
        "流れをいくつか読んだあとに読むと、点がつながる（下から組み立てる）。",
        "流れで出会った関数を手がかりに、モジュールの中を通して読む。",
        items,
        max(0, len(ranked) - lim.core),
    )


def _check(
    g: _Graph, picked: list[str], test_entries: list[EntryPoint], lim: Limits
) -> RoadmapStep:
    tests = {e.node_id for e in test_entries}
    items: list[RoadmapItem] = []
    omitted = 0
    for target in picked:
        dist = g.back_distance(target)
        found = sorted((dist[t], t) for t in tests if t in dist and t != target)
        omitted += max(0, len(found) - lim.tests_per_entry)
        for d, t in found[: lim.tests_per_entry]:
            file, line = _where(g, t)
            items.append(
                RoadmapItem(
                    len(items) + 1, t, f"{t} → {target}", file, line, {"distance": d}, target
                )
            )
    how = (
        "テストを読んで、入口に何を渡すと何が返るかを確かめる。読んだ流れと合うかを自分で予想してから読む。"
        if items
        else "代表の入口に届くテストも見本も見つからない。流れを読んだあと、入口の引数と返り値を自分で書き出して確かめる。"
    )
    return RoadmapStep(
        "check",
        5,
        "テストと見本で確かめる",
        "テストと使い方の見本は、答え合わせになる。予想してから確かめると記憶に残る。",
        how,
        items,
        omitted,
    )
