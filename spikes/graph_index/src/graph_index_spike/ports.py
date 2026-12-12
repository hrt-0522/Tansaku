"""口（ポート）。中心はこの形だけを知り、道具は adapters に置く。"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from .domain import Edge, EntryPoint, Graph, TraceRow
from .facts import ModuleFacts


class SourceParser(Protocol):
    def parse(self, root: Path) -> list[ModuleFacts]: ...


class SymbolResolver(Protocol):
    """フレームワークのアダプターが式を結ぶのに使う。"""

    def resolve_expr(self, expr, scope: str): ...

    def module_binding(self, module: str, name: str): ...


class FrameworkAdapter(Protocol):
    name: str

    def detect(
        self, facts: list[ModuleFacts], resolver: SymbolResolver
    ) -> tuple[list[EntryPoint], list[Edge]]: ...


class GraphStore(Protocol):
    def save(self, graph: Graph) -> None: ...

    def trace(self, entry_id: str, max_depth: int = 50) -> list[TraceRow]: ...

    def unreachable_functions(self) -> list[str]: ...

    def stats(self) -> dict: ...
