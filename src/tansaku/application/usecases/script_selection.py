"""補助スクリプトの生成範囲と、選択を戻せる保存方法（ADR 0105・0107）。"""

from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from tansaku.application.ports import InsightStore
from tansaku.application.usecases.course import SelectedMap, course
from tansaku.domain.map import CodeMap


def candidates(m: CodeMap) -> dict[str, str]:
    paths = {n.id: n.path for n in m.nodes}
    scripts: dict[str, str] = {}
    protected = set()
    for e in m.entry_points:
        path = paths.get(e.node_id, "")
        if (e.framework, e.kind) != ("script", "main"):
            protected.add(path)
        elif {"scripts", "tools"} & set(path.split("/")[:-1]):
            scripts[e.node_id] = path
    if not scripts:
        return {}
    eligible = _entries(m)
    return {k: p for k, p in scripts.items() if p not in protected and k in eligible}


def _entries(m: CodeMap) -> set[str]:
    # 章を持たない同形の入口も数える。見本・テストの扱いは教科書に合わせる。
    c = course(m)
    return {e for ch in c.chapters for e in ch.entries} | {e for p in c.parts for e in p.same_shape}


def select(m: CodeMap, excluded: set[str]) -> CodeMap:
    if not excluded:
        return m
    if not _entries(m) - excluded:
        # 最後の入口を外しても、見本やテストを代わりに生成しない。
        return SelectedMap()
    paths = {n.id: n.path for n in m.nodes}
    entries = [e for e in m.entry_points if e.node_id not in excluded]
    links: dict[str, set[str]] = defaultdict(set)
    for edge in m.edges:
        if edge.dst in paths and edge.src in paths:
            links[paths[edge.src]].add(paths[edge.dst])

    def reach(roots: set[str]) -> set[str]:
        seen: set[str] = set()
        todo = list(roots)
        while todo:
            path = todo.pop()
            if path not in seen:
                seen.add(path)
                todo.extend(links[path] - seen)
        return seen

    # 残す入口・独立したファイルからも使う部品は、型や依存先を含めて残す。
    affected = reach({paths[k] for k in excluded})
    retained = {paths[e.node_id] for e in entries if e.node_id in paths}
    removed = affected - reach(retained | (set(paths.values()) - affected))
    nodes = [n for n in m.nodes if n.path not in removed]
    ids = {n.id for n in nodes}
    edges = [e for e in m.edges if e.src in ids and (e.dst is None or e.dst in ids)]
    return SelectedMap(
        nodes, edges, entries, {e: ch.id for ch in course(m).chapters for e in ch.entries}
    )


@dataclass
class Selection:
    items: dict[str, str]
    excluded: set[str]
    code_map: CodeMap

    @classmethod
    def load(cls, m: CodeMap, store: InsightStore, repo: str) -> "Selection":
        items = candidates(m)
        excluded = set(items)
        if items:
            key = repo + "\0scripts"
            saved = store.get("scripts", key, "v2")
            if saved is not None:
                excluded.difference_update(saved["included"])
            elif (legacy := store.get("scripts", key, "v1")) is not None:
                # 空の除外一覧は全件を含めるという明示設定。
                excluded.intersection_update(legacy["excluded"])
        return cls(items, excluded, select(m, excluded))

    def save(self, store: InsightStore, repo: str) -> None:
        included = sorted(self.items.keys() - self.excluded)
        store.put("scripts", repo + "\0scripts", "v2", {"included": included})

    def remember_partial(self, store: InsightStore, repo: str) -> None:
        if self.excluded:
            store.put(
                "selected:scope", repo + "\0scripts", "v1", {"excluded": sorted(self.excluded)}
            )

    def alternatives(
        self, original: CodeMap, store: InsightStore, repo: str
    ) -> Iterator["Selection"]:
        """閲覧時だけ、前回の部分生成と全件の記録もそれぞれの地図で照合する。"""
        if not self.items:
            return
        saved = store.get("selected:scope", repo + "\0scripts", "v1")
        if saved:
            previous = set(saved["excluded"])
            if previous != self.excluded and previous <= self.items.keys():
                yield Selection(self.items, previous, select(original, previous))
        if self.excluded:
            yield Selection(self.items, set(), original)

    @property
    def empty(self) -> bool:
        return bool(self.excluded) and not self.code_map.entry_points

    def view(self, original: CodeMap) -> dict[str, Any]:
        sizes = {ch.entry: len(ch.steps) for ch in course(original).chapters if ch.entry}
        chapters = [ch for ch in course(self.code_map).chapters if ch.entry]
        return {
            "pending": False,  # 旧クライアントにも選択待ちを返さない。
            "empty": self.empty,
            "items": [
                {"id": k, "file": p, "steps": sizes.get(k, 0)}
                for k, p in sorted(self.items.items())
            ],
            "excluded": sorted(self.excluded),
            "chapters": len(chapters),
            "steps": sum(len(ch.steps) for ch in chapters),
        }


class SelectedStore:
    """部分生成の結果だけを別枠に置く。全件との間でも同じ入力なら再利用する。"""

    def __init__(self, store: InsightStore, partial: bool) -> None:
        self.store = store
        self.partial = partial
        self.consent = store.consent
        self.set_consent = store.set_consent
        self.forget_repo = store.forget_repo

    def get(self, kind: str, key: str, digest: str) -> dict[str, Any] | None:
        if kind == "generation" and not self.partial:
            return self.store.get(kind, key, digest)
        first, second = kind, "selected:" + kind
        if self.partial:
            first, second = second, first
        return self.store.get(first, key, digest) or self.store.get(second, key, digest)

    def put(self, kind: str, key: str, digest: str, payload: dict[str, Any]) -> None:
        if self.partial:
            kind = "selected:" + kind
        self.store.put(kind, key, digest, payload)

    def has(self, kind: str, key: str) -> bool:
        return self.store.has(kind, key) or self.store.has("selected:" + kind, key)

    def latest(self, kind: str, key: str) -> dict[str, Any] | None:
        if not self.partial:
            return self.store.latest(kind, key)
        row = self.store.latest("selected:" + kind, key)
        return row if row and row.get("scope") else None

    def prune(self, kind: str, repo: str, keep: set[str]) -> int:
        return 0 if self.partial else self.store.prune(kind, repo, keep)
