"""道具を組み立てる場所（composition root）。中心は道具を知らないので、ここで選んで渡す。"""

from __future__ import annotations

from pathlib import Path

from code_reading_assistant.adapters.frameworks.builtin import (
    AlembicAdapter,
    CliAdapter,
    FastAPIAdapter,
    LibraryAdapter,
    ProjectScriptsAdapter,
    PydanticAdapter,
    PytestAdapter,
    ScriptAdapter,
)
from code_reading_assistant.adapters.parsing.treesitter_python import TreeSitterParser
from code_reading_assistant.application.ports import FrameworkAdapter
from code_reading_assistant.application.usecases.indexing import index_repository
from code_reading_assistant.domain.map import CodeMap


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


def index(root: Path) -> CodeMap:
    """既定の道具で、手元のフォルダの地図を作る。"""
    return index_repository(root, TreeSitterParser(), default_frameworks(root))
