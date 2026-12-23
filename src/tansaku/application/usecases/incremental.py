"""解説の入力・依存先と全再生成の世代（ADR 0088）。"""

import hashlib
import json
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from functools import cache
from typing import Any
from uuid import uuid4

from tansaku.application.ports import InsightStore, ToolSpec
from tansaku.application.usecases import architect_prompt, architecture, effects, narrator_prompt
from tansaku.application.usecases.course import course
from tansaku.domain import insight, narration
from tansaku.domain.map import CodeMap, NodeKind


def fingerprint(*values: object) -> str:
    encoded = json.dumps(values, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(encoded.encode()).hexdigest()


@dataclass
class Inputs:
    module: Callable[[str], str]
    whole: str
    owners: dict[str, str]
    settings: str
    evidence: effects.Evidence
    scope: str

    def display(self, kind: str, key: str) -> dict[str, str]:
        """指示文が変わったときも保存した対象と範囲を照合できるようにする。"""
        return {"scope": fingerprint(self.scope, kind, key), "settings": self.settings}

    def chapters(
        self, code_map: CodeMap, roles: dict[str, str], names: dict[str, str]
    ) -> dict[str, str]:
        result = {"book": fingerprint(self.whole, names)}
        for chapter in course(code_map).chapters:
            if chapter.entry is None:
                continue
            used = {self.owners.get(step.node_id, "") for step in chapter.steps}
            result[f"chapter:{chapter.entry}"] = fingerprint(
                self.settings,
                names.get(chapter.part or ""),
                [(m, self.module(m), roles.get(m)) for m in sorted(used)],
            )
        return result


def inputs(
    code_map: CodeMap,
    store: InsightStore,
    repo: str,
    model_id: str,
    read: Callable[[str], str] | None,
    *,
    files: dict[str, str] | None = None,
    force: bool = False,
    pre_access: bool = False,
    view_sources: dict[str, str | None] | None = None,
) -> Inputs:
    key = repo + "\0generation"
    if force:
        store.put("generation", key, "v1", {"id": uuid4().hex})
    generation = store.get("generation", key, "v1")
    settings = fingerprint(
        generation,
        model_id,
        read is not None,
        insight.PROMPT_VERSION,
        insight.OVERVIEW_VERSION,
        narration.NARRATOR_VERSION,
        architect_prompt.SYSTEM,
        architect_prompt.MODULE_RULES,
        architect_prompt.OVERVIEW_RULES,
        architect_prompt.MODULES_SCHEMA,
        architect_prompt.OVERVIEW_SCHEMA,
        narrator_prompt.SYSTEM,
        narrator_prompt.BOOK_CACHE_RULES,
        narrator_prompt.PRE_ACCESS_CHAPTER_RULES if pre_access else narrator_prompt.CHAPTER_RULES,
        narrator_prompt.MORE_RULES,
        narrator_prompt.EXAMPLE_STEP,
        narrator_prompt.book_schema(),
        narrator_prompt.chapter_schema(),
        narrator_prompt.more_schema(),
    )
    nodes = {n.id: n for n in code_map.nodes}
    owners = {n: architecture.module_of(n, nodes) for n in nodes}
    layers = architecture.module_layers(code_map)
    facts: dict[str, list[object]] = defaultdict(list)
    targets: dict[str, set[str]] = defaultdict(set)
    for node in code_map.nodes:
        # fingerprint の default=str が使った当時の dataclass 表現を復元する。
        fact = str(node).rsplit(", class_shape=", 1)[0] + ")" if pre_access else node
        facts[owners[node.id]].append(fact)
    for entry in code_map.entry_points:
        item = str(entry).rsplit(", route_name=", 1)[0] + ")" if pre_access else entry
        facts[owners.get(entry.node_id, "")].append(item)
    for edge in code_map.edges:
        src, dst = owners.get(edge.src, ""), owners.get(edge.dst or "", "")
        facts[src].append(edge)
        if dst and dst != src:
            targets[src].add(dst)
            # 呼び元の一覧・件数もモジュールの材料に入る。
            facts[dst].append((edge.src, edge.dst, edge.kind, edge.status))

    evidence = effects.Evidence(code_map, owners, read)
    for module, calls in evidence.targets.items():
        targets[module].update(owners[key] for key in calls if owners[key] != module)

    def source(path: str) -> str | None:
        if files is not None and path in files:
            return files[path]
        if read is None:
            return None
        if view_sources is None:
            return fingerprint(read(path))
        # 閲覧中は現行と旧版で同じ本文指紋を使う。欠落は空のファイルとも区別する。
        if path not in view_sources:
            try:
                view_sources[path] = fingerprint(read(path))
            except (OSError, KeyError):
                view_sources[path] = None
        return view_sources[path]

    sources = {n.id: source(n.path) for n in code_map.nodes if n.kind == NodeKind.MODULE}
    scope = fingerprint(
        repo,
        generation,
        model_id,
        read is not None,
        files,
        sources,
        code_map.nodes,
        code_map.edges,
        code_map.entry_points,
    )
    local = {
        n.id: fingerprint(
            settings,
            layers.get(n.id),
            facts[n.id],
            sources[n.id],
        )
        for n in code_map.nodes
        if n.kind == NodeKind.MODULE
    }

    # 循環があっても各参照先を一度だけ含める。
    @cache
    def dependencies(root: str) -> str:
        seen: set[str] = set()
        pending = [root]
        while pending:
            current = pending.pop()
            if current not in seen:
                seen.add(current)
                pending.extend(targets.get(current, ()))
        return fingerprint([(m, local.get(m)) for m in sorted(seen)])

    return Inputs(
        dependencies,
        fingerprint(settings, local),
        owners,
        settings,
        evidence,
        scope,
    )


@dataclass
class Reading:
    """閲覧だけで使う照合情報。現行の完了判定には context だけを使う。"""

    context: dict[str, str] = field(default_factory=dict)
    inputs: Inputs | None = None
    old_context: dict[str, str] = field(default_factory=dict)

    def previous(self, store: InsightStore, kind: str, key: str) -> dict[str, Any] | None:
        row = store.latest(kind, key)
        if (
            row
            and self.inputs
            and row.get("scope") == self.inputs.display(kind, key)["scope"]
            and row.get("settings")
            and row["settings"] != self.inputs.settings
        ):
            return row
        return None


class ChapterStore:
    """既存の章・パートの材料指紋に、参照先と前段の生成結果を加える。"""

    def __init__(
        self,
        store: InsightStore,
        context: dict[str, str],
        *,
        inputs: Inputs | None = None,
        reading: Reading | None = None,
    ) -> None:
        self.inputs = inputs
        self.reading = reading
        self.store = store
        self.context = context
        self.has = store.has
        self.prune = store.prune
        self.consent = store.consent
        self.set_consent = store.set_consent
        self.forget_repo = store.forget_repo

    def _digest(self, kind: str, key: str, digest: str) -> str:
        name = key.split("\0", 1)[1]
        if kind == "chapter_more":
            name = name.rsplit("#", 1)[0]
        return fingerprint(self.context[name], digest)

    def get(self, kind: str, key: str, digest: str) -> dict[str, Any] | None:
        return self.store.get(kind, key, self._digest(kind, key, digest))

    def put(self, kind: str, key: str, digest: str, payload: dict[str, Any]) -> None:
        display = self.inputs.display(kind, key) if self.inputs else {}
        self.store.put(
            kind, key, self._digest(kind, key, digest), {**payload, "scoped": True, **display}
        )

    def previous(
        self, kind: str, key: str, digest: str, older: tuple[str, ...] = ()
    ) -> dict[str, Any] | None:
        if not self.reading:
            return None
        row = self.reading.previous(self.store, kind, key)
        if not row and self.reading.old_context:
            old = ChapterStore(self.store, self.reading.old_context)
            row = old.get(kind, key, digest)
        if row and row.get("scoped"):
            return {**row, "previous": True}
        # ADR 0068 の旧形式でも鍵だけでは表示しない。送信条件と材料を照合する。
        if self.latest(kind, key) and not self.has(
            "generation", key.split("\0", 1)[0] + "\0generation"
        ):
            for candidate in (digest, *older):
                row = self.store.get(kind, key, candidate)
                if row and not row.get("scoped"):
                    return {**row, "previous": True}
        return None

    def latest(self, kind: str, key: str) -> dict[str, Any] | None:
        # ADR 0068 の旧形式のみ暫定表示する。新形式では指紋を迂回しない。
        last = self.store.latest(kind, key)
        return None if last and last.get("scoped") else last


def tracked(tools: list[ToolSpec], used: set[str]) -> list[ToolSpec]:
    """任意の点やファイルを参照できる道具を使った答えは、地図全体に依存する。"""

    def wrap(tool: ToolSpec) -> ToolSpec:
        def run(args: dict[str, Any]) -> dict[str, Any]:
            used.add(tool.name)
            return tool.run(args)

        return replace(tool, run=run)

    return [wrap(tool) for tool in tools]
