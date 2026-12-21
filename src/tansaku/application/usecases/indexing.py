"""索引役のユースケース：読む → 型を教える → 結ぶ → 入口を見つける → 地図の決まりを確かめる。

道具（読む役・フレームワーク）は口の後ろにある。組み立てるのは入口（entrypoints）。
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from tansaku.application.ports import (
    FrameworkAdapter,
    GraphStore,
    ParsedSources,
    SourceParser,
    SourceSnapshot,
)
from tansaku.domain.map import CodeMap, MapKey, check_map
from tansaku.languages import go, rust, typescript
from tansaku.languages.python.resolver import Resolver

SCHEMA_VERSION = 8  # Rust の地図を含める
"""地図の形の版。点やつながりの意味・作り方を変えたら上げる（古い地図は使われなくなる）。"""


class InvalidMapError(ValueError):
    """地図の決まりに外れた。残さない。"""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("地図の決まりに外れた：" + "；".join(errors[:20]))
        self.errors = errors


def index_repository(
    root: Path, parser: SourceParser, frameworks: Sequence[FrameworkAdapter]
) -> CodeMap:
    parsed = parser.parse(root)
    facts = parsed.python if isinstance(parsed, ParsedSources) else parsed
    resolver = Resolver.build(facts)
    for fw in frameworks:
        fw.prepare(facts, resolver)  # 結ぶ前に、フレームワークが分かる型を教える
    code_map = resolver.build_graph()
    for fw in frameworks:
        entries, edges = fw.detect(facts, resolver)
        code_map.entry_points += entries
        code_map.edges += edges
    if isinstance(parsed, ParsedSources):
        for graph in (
            typescript.resolve(parsed.typescript),
            go.resolve(parsed.go),
            rust.resolve(parsed.rust),
        ):
            code_map.nodes.extend(graph.nodes)
            code_map.edges.extend(graph.edges)
            code_map.entry_points.extend(graph.entry_points)
    errors = check_map(code_map)
    if errors:
        raise InvalidMapError(errors)
    return code_map


def map_key(
    root: Path,
    frameworks: Sequence[FrameworkAdapter],
    snapshot: SourceSnapshot,
    repo: str | None = None,
) -> MapKey:
    """地図の鍵：（リポジトリ・中身の指紋・形の版・アダプターの組）。

    repo はワークスペースの出どころ（ADR 0041）。無ければフォルダの場所。
    """
    return MapKey(
        repo or str(root.resolve()),
        snapshot.fingerprint(root),
        SCHEMA_VERSION,
        tuple(fw.name for fw in frameworks),
    )


def index_cached(
    root: Path,
    parser: SourceParser,
    frameworks: Sequence[FrameworkAdapter],
    store: GraphStore,
    snapshot: SourceSnapshot,
    repo: str | None = None,
) -> CodeMap:
    """同じ鍵の地図が置き場にあれば使い回す。無ければ作って残す（ADR 0026）。"""
    return index_with_key(root, parser, frameworks, store, snapshot, repo)[0]


def index_with_key(
    root: Path,
    parser: SourceParser,
    frameworks: Sequence[FrameworkAdapter],
    store: GraphStore,
    snapshot: SourceSnapshot,
    repo: str | None = None,
) -> tuple[CodeMap, MapKey]:
    """index_cached と同じ。地図の鍵も返す（開いた地図の記録に残すため。ADR 0043）。"""
    key = map_key(root, frameworks, snapshot, repo)
    if store.has(key):
        cached = store.load(key)
        if cached is not None:
            return cached, key
    code_map = index_repository(root, parser, frameworks)
    store.save(key, code_map)
    return code_map, key
