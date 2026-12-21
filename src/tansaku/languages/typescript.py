"""TypeScript の名前解決。ファイルをまたぐのは明示された import と export だけ。"""

from __future__ import annotations

import posixpath
from dataclasses import dataclass, field
from pathlib import Path

from tansaku.domain.map import CodeMap, Edge, EdgeKind, EdgeStatus, EntryPoint, Node, NodeKind


def source(path: Path) -> bool:
    return path.suffix in (".ts", ".tsx") and not path.name.endswith(".d.ts")


@dataclass
class Import:
    path: str
    line: int
    names: dict[str, str]  # 手元の名前 → 公開名（* は名前空間）


@dataclass
class Call:
    owner: str
    line: int
    raw: str
    receiver: str = ""
    construct: bool = False


@dataclass
class Module:
    node: Node
    definitions: list[Node] = field(default_factory=list)
    imports: list[Import] = field(default_factory=list)
    exports: dict[str, str] = field(default_factory=dict)
    calls: list[Call] = field(default_factory=list)
    bindings: dict[tuple[str, str], str] = field(default_factory=dict)
    hidden: set[str] = field(default_factory=set)
    error: int = 0


def _target(path: str, spec: str, modules: dict[str, Module]) -> Module | None:
    base = posixpath.normpath(posixpath.join(posixpath.dirname(path), spec))
    if base.endswith((".ts", ".tsx")):
        return modules.get(base)
    base = base.removesuffix(".js")
    matches = [
        modules[base + s] for s in (".ts", ".tsx", "/index.ts", "/index.tsx") if base + s in modules
    ]
    return matches[0] if len(matches) == 1 else None


def resolve(modules: dict[str, Module]) -> CodeMap:
    graph = CodeMap()
    symbols: dict[tuple[str, str], Node | None] = {}
    for mod in modules.values():
        graph.nodes.append(mod.node)
        graph.nodes.extend(mod.definitions)
        if mod.error:
            graph.edges.append(
                Edge(
                    mod.node.id,
                    None,
                    EdgeKind.REFERENCES,
                    EdgeStatus.UNRESOLVED,
                    "syntax_error",
                    line=mod.error,
                )
            )
        for node in mod.definitions:
            key = (node.parent or "", node.name)
            symbols[key] = None if key in symbols else node
            graph.edges.append(
                Edge(key[0], node.id, EdgeKind.CONTAINS, EdgeStatus.RESOLVED, line=node.line_start)
            )
    nodes = {n.id: n for n in graph.nodes}
    for mod in modules.values():
        root = mod.node.id
        imports: dict[str, tuple[Module | None, str, str]] = {}
        for imp in mod.imports:
            local = imp.path.startswith(("./", "../"))
            target = _target(mod.node.path, imp.path, modules) if local else None
            status = (
                EdgeStatus.RESOLVED
                if target
                else EdgeStatus.UNRESOLVED
                if local
                else EdgeStatus.EXTERNAL
            )
            graph.edges.append(
                Edge(
                    root,
                    target.node.id if target else None,
                    EdgeKind.IMPORTS,
                    status,
                    "missing_module" if local and not target else None,
                    imp.path,
                    imp.line,
                    target=None if local else imp.path,
                )
            )
            for name, exported in imp.names.items():
                imports[name] = (target, exported, "" if local else imp.path)

        public = set(mod.exports.values())
        for node in mod.definitions:
            if node.parent == root and (node.name in public or node.name == "main"):
                graph.entry_points.append(
                    EntryPoint(node.id, "typescript", "main" if node.name == "main" else "export")
                )
            elif (
                node.parent
                and node.id not in mod.hidden
                and nodes[node.parent].kind == NodeKind.CLASS
                and nodes[node.parent].name in public
                and nodes[node.parent].parent == root
            ):
                graph.entry_points.append(EntryPoint(node.id, "typescript", "method"))
        if any(c.owner == root for c in mod.calls):
            graph.entry_points.append(EntryPoint(root, "typescript", "script"))
        for call in mod.calls:
            dst, external, reason = _lookup(call, mod, nodes, symbols, imports)
            if dst and call.construct:
                dst = symbols.get((dst.id, "constructor"), dst)
            if dst:
                graph.edges.append(
                    Edge(
                        call.owner,
                        dst.id,
                        EdgeKind.CALLS,
                        EdgeStatus.RESOLVED,
                        raw=call.raw,
                        line=call.line,
                    )
                )
            elif external:
                graph.edges.append(
                    Edge(
                        call.owner,
                        None,
                        EdgeKind.CALLS,
                        EdgeStatus.EXTERNAL,
                        raw=call.raw,
                        line=call.line,
                        target=external,
                    )
                )
            else:
                graph.edges.append(
                    Edge(
                        call.owner,
                        None,
                        EdgeKind.CALLS,
                        EdgeStatus.UNRESOLVED,
                        reason,
                        call.raw,
                        call.line,
                    )
                )
    return graph


def _lookup(
    call: Call,
    mod: Module,
    nodes: dict[str, Node],
    symbols: dict[tuple[str, str], Node | None],
    imports: dict[str, tuple[Module | None, str, str]],
) -> tuple[Node | None, str, str]:
    name = call.receiver or call.raw
    member = call.raw.rsplit(".", 1)[-1] if call.receiver else ""
    scope = nodes[call.owner]
    while True:
        if scope.kind == NodeKind.CLASS:
            if name == "this":
                return symbols.get((scope.id, member)), "", "attribute"
        else:
            key = (scope.id, name)
            if key in mod.bindings:
                name = mod.bindings[key]
                if not name or not member:
                    return None, "", "unknown_name"
                key = (scope.id, name)
            if key in symbols:
                found = symbols[key]
                if member and found:
                    found = symbols.get((found.id, member))
                return found, "", "unknown_name"
        if not scope.parent:
            break
        scope = nodes[scope.parent]
    if name not in imports:
        return None, "", "attribute" if member else "unknown_name"
    target, exported, external = imports[name]
    if not target:
        return None, external, "missing_module"
    if exported == "*":
        exported, member = member, ""
    found = symbols.get((target.node.id, target.exports.get(exported, "")))
    if found and member:
        found = symbols.get((found.id, member))
    return found, "", "missing_symbol"
