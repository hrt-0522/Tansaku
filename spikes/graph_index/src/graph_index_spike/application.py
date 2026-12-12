"""使い方の筋（ユースケース）：読む → 結ぶ → 入口を見つける。道具は口の後ろ。"""

from __future__ import annotations

from pathlib import Path

from .adapters.frameworks import (
    AlembicAdapter,
    CliAdapter,
    FastAPIAdapter,
    LibraryAdapter,
    ProjectScriptsAdapter,
    PydanticAdapter,
    PytestAdapter,
    ScriptAdapter,
)
from .adapters.treesitter_parser import TreeSitterParser
from .domain import Graph
from .ports import FrameworkAdapter, SourceParser
from .resolver import Resolver


def index_repository(
    root: Path,
    parser: SourceParser | None = None,
    frameworks: list[FrameworkAdapter] | None = None,
) -> Graph:
    parser = parser or TreeSitterParser()
    frameworks = (
        frameworks
        if frameworks is not None
        else [
            FastAPIAdapter(),
            ScriptAdapter(),
            PytestAdapter(),
            AlembicAdapter(),
            PydanticAdapter(),
            LibraryAdapter(),
            CliAdapter(),
            ProjectScriptsAdapter(Path(root)),
        ]
    )
    facts = parser.parse(Path(root))
    resolver = Resolver.build(facts)
    for fw in frameworks:
        prepare = getattr(fw, "prepare", None)
        if prepare is not None:  # 結ぶ前に、フレームワークが分かる型を教える
            prepare(facts, resolver)
    graph = resolver.build_graph()
    for fw in frameworks:
        entries, edges = fw.detect(facts, resolver)
        graph.entry_points += entries
        graph.edges += edges
    return graph
