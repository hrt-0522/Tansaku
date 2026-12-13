"""道具を組み立てる場所（composition root）。中心は道具を知らないので、ここで選んで渡す。"""

from __future__ import annotations

from pathlib import Path

from tansaku.adapters.frameworks.builtin import (
    AlembicAdapter,
    CliAdapter,
    FastAPIAdapter,
    LibraryAdapter,
    ProjectScriptsAdapter,
    PydanticAdapter,
    PytestAdapter,
    ScriptAdapter,
)
from tansaku.adapters.parsing.treesitter_python import TreeSitterParser
from tansaku.adapters.source.local import LocalSnapshot
from tansaku.adapters.store.duckdb_store import DuckDbGraphStore
from tansaku.application.ports import FrameworkAdapter
from tansaku.application.usecases.indexing import index_cached, index_repository
from tansaku.domain.map import CodeMap


def default_frameworks(root: Path) -> list[FrameworkAdapter]:
    """既定のフレームワークのアダプターの組（ADR 0009）。"""
    return [
        FastAPIAdapter(),
        ScriptAdapter(),
        PytestAdapter(),
        AlembicAdapter(),
        PydanticAdapter(),
        LibraryAdapter(),
        CliAdapter(),
        ProjectScriptsAdapter(root),
    ]


def index(root: Path, cache_dir: Path | None = None) -> CodeMap:
    """既定の道具で、手元のフォルダの地図を作る。

    cache_dir を渡すと、そこの maps.duckdb に地図を残し、同じ中身なら使い回す（ADR 0026）。
    """
    frameworks = default_frameworks(root)
    if cache_dir is None:
        return index_repository(root, TreeSitterParser(), frameworks)
    cache_dir.mkdir(parents=True, exist_ok=True)
    store = DuckDbGraphStore(cache_dir / "maps.duckdb")
    try:
        return index_cached(root, TreeSitterParser(), frameworks, store, LocalSnapshot())
    finally:
        store.close()
