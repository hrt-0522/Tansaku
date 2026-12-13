"""道具を組み立てる場所（composition root）。中心は道具を知らないので、ここで選んで渡す。"""

from __future__ import annotations

import tempfile
from collections.abc import Callable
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
from tansaku.adapters.source.git import GitRemoteSource
from tansaku.adapters.source.local import LocalCopySource, LocalSnapshot
from tansaku.adapters.store.duckdb_store import DuckDbGraphStore
from tansaku.application.ports import FrameworkAdapter, RepositorySource, Workspace
from tansaku.application.usecases.indexing import index_cached, index_repository
from tansaku.domain.intake import GitSpec, Spec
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


def workspaces_dir(cache_dir: Path | None) -> Path:
    """ワークスペースの置き場：地図の置き場の workspaces/。残さないときは一時フォルダ。"""
    if cache_dir is None:
        return Path(tempfile.mkdtemp(prefix="tansaku-ws-"))
    return cache_dir / "workspaces"


def open_source(
    spec: Spec,
    work_dir: Path,
    token_for: Callable[[str], str | None] | None = None,
    remote: RepositorySource | None = None,
) -> Workspace:
    """取り込み元から、Tansaku が持つワークスペースを用意する（ADR 0041）。"""
    if isinstance(spec, GitSpec):
        return (remote or GitRemoteSource(work_dir, token_for=token_for)).prepare(spec)
    return LocalCopySource(work_dir).prepare(spec)


def index_workspace(ws: Workspace, cache_dir: Path | None = None) -> CodeMap:
    """ワークスペースの地図を作る。鍵のリポジトリは出どころ（URL か元のパス）にする。"""
    frameworks = default_frameworks(ws.root)
    if cache_dir is None:
        return index_repository(ws.root, TreeSitterParser(), frameworks)
    cache_dir.mkdir(parents=True, exist_ok=True)
    store = DuckDbGraphStore(cache_dir / "maps.duckdb")
    try:
        return index_cached(
            ws.root, TreeSitterParser(), frameworks, store, LocalSnapshot(), ws.repo
        )
    finally:
        store.close()
