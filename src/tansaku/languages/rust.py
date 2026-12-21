"""mod で宣言された範囲に限って Rust の名前を照合する。"""

from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from tansaku.domain.map import CodeMap, Edge, EdgeKind, EdgeStatus, EntryPoint, Node


def source(path: Path) -> bool:
    return path.suffix == ".rs" and "target" not in path.parts[:-1]


@dataclass
class Call:
    owner: str
    raw: str
    line: int
    path: str
    reason: str = "unknown_name"
    factory: str = ""


@dataclass
class Module:
    # インライン mod はファイルの中の名前空間として扱う。
    file: Node
    namespace: str = ""
    error: int = 0
    children: list[tuple[str, int, bool]] = field(default_factory=list)
    aliases: dict[str, str] = field(default_factory=dict)
    definitions: list[tuple[Node, str, str]] = field(default_factory=list)
    returns_self: set[str] = field(default_factory=set)
    calls: list[Call] = field(default_factory=list)

    @property
    def key(self) -> str:
        return self.file.id + self.namespace


def _children(module: Module, files: dict[Path, str], graph: CodeMap) -> dict[str, str]:
    path = Path(module.file.path)
    directory = path.parent
    if path.stem not in ("main", "lib", "mod") and directory.name != "bin":
        directory /= path.stem
    directory = directory.joinpath(*module.namespace.split("."))
    children: dict[str, str] = {}
    for name, line, inline in module.children:
        if inline:
            target = module.key + "." + name
        else:
            base = directory / name.removeprefix("r#")
            choices = [files[p] for p in (base.with_suffix(".rs"), base / "mod.rs") if p in files]
            target = choices[0] if len(choices) == 1 else ""
            graph.edges.append(
                Edge(
                    module.file.id,
                    target or None,
                    EdgeKind.IMPORTS,
                    EdgeStatus.RESOLVED if target else EdgeStatus.UNRESOLVED,
                    None if target else "missing_module",
                    name,
                    line,
                )
            )
        children[name] = "" if name in children else target
    return children


def resolve(modules: list[Module]) -> CodeMap:
    graph = CodeMap()
    files = {Path(m.file.path): m.key for m in modules if not m.namespace}
    children: dict[str, dict[str, str]] = {}
    parents: dict[str, set[str]] = defaultdict(set)
    symbols: dict[tuple[str, str], Node | None] = {}
    for m in modules:
        if not m.namespace:
            graph.nodes.append(m.file)
        if m.error:
            graph.edges.append(
                Edge(
                    m.key,
                    None,
                    EdgeKind.REFERENCES,
                    EdgeStatus.UNRESOLVED,
                    "syntax_error",
                    line=m.error,
                )
            )
        children[m.key] = _children(m, files, graph)
        for child in children[m.key].values():
            if child:
                parents[child].add(m.key)
        for node, receiver, _ in m.definitions:
            graph.nodes.append(node)
            graph.edges.append(
                Edge(
                    m.file.id, node.id, EdgeKind.CONTAINS, EdgeStatus.RESOLVED, line=node.line_start
                )
            )
            key = m.key, receiver + node.name
            symbols[key] = None if key in symbols else node

    def lookup(m: Module, path: str) -> Node | None:
        if not path:
            return None
        parts = path.split("::")
        current = m.key
        if parts[0] in m.aliases:
            path = m.aliases[parts[0]]
            if not path:
                return None
            parts = path.split("::") + parts[1:]
        if parts[0] == "crate":
            parts.pop(0)
            seen = set()
            while parents[current]:
                if current in seen or len(parents[current]) != 1:
                    return None
                seen.add(current)
                current = next(iter(parents[current]))
        elif parts[0] == "self":
            parts.pop(0)
        while parts and parts[0] == "super":
            if len(parents[current]) != 1:
                return None
            current = next(iter(parents[current]))
            parts.pop(0)
        while len(parts) > 1 and parts[0] in children[current]:
            current = children[current][parts.pop(0)]
            if not current:
                return None
        return symbols.get((current, "::".join(parts)))

    factories = {owner for m in modules for owner in m.returns_self}
    for m in modules:
        for node, receiver, kind in m.definitions:
            if (
                kind
                and symbols[m.key, receiver + node.name]
                and not (kind == "main" and parents[m.key])
            ):
                graph.entry_points.append(EntryPoint(node.id, "rust", kind))
        for call in m.calls:
            dst = lookup(m, call.path)
            if call.factory:
                factory = lookup(m, call.factory)
                if not factory or factory.id not in factories:
                    dst = None
            graph.edges.append(
                Edge(
                    call.owner,
                    dst.id if dst else None,
                    EdgeKind.CALLS,
                    EdgeStatus.RESOLVED if dst else EdgeStatus.UNRESOLVED,
                    None if dst else call.reason,
                    call.raw,
                    call.line,
                )
            )
    return graph
