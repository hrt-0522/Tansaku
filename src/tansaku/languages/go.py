"""Go の名前はディレクトリと package ごとに結ぶ。import の別名はファイル内だけ。"""

from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from tansaku.domain.map import CodeMap, Edge, EdgeKind, EdgeStatus, EntryPoint, Node


def source(path: Path) -> bool:
    return "vendor" not in path.parts[:-1] and (path.suffix == ".go" or path.name == "go.mod")


@dataclass
class Call:
    owner: str
    raw: str
    line: int
    name: str
    receiver: str = ""
    qualifier: str = ""


@dataclass
class File:
    node: Node
    import_path: str
    module: str
    definitions: list[tuple[Node, str]] = field(default_factory=list)
    imports: list[tuple[str, str, int]] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)
    startup: set[str] = field(default_factory=set)
    error: int = 0

    @property
    def package(self) -> tuple[str, str]:
        return str(Path(self.node.path).parent), self.node.name


def resolve(files: list[File]) -> CodeMap:
    graph = CodeMap()
    type Symbols = dict[tuple[tuple[str, str], str, str], Node | None]
    symbols: Symbols = {}
    packages: dict[str, list[File]] = defaultdict(list)
    test_symbols: Symbols = {}
    for file in files:
        root = file.node.id
        graph.nodes.append(file.node)
        if file.error:
            graph.edges.append(
                Edge(
                    root,
                    None,
                    EdgeKind.REFERENCES,
                    EdgeStatus.UNRESOLVED,
                    "syntax_error",
                    line=file.error,
                )
            )
            continue
        if file.import_path and not file.node.path.endswith("_test.go"):
            packages[file.import_path].append(file)
        for node, recv in file.definitions:
            graph.nodes.append(node)
            graph.edges.append(
                Edge(root, node.id, EdgeKind.CONTAINS, EdgeStatus.RESOLVED, line=node.line_start)
            )
            key = file.package, recv, node.name
            table = test_symbols if file.node.path.endswith("_test.go") else symbols
            table[key] = None if key in table else node

    for file in files:
        for node, recv in file.definitions:
            if file.node.path.endswith("_test.go"):
                if not recv and node.name.startswith(("Test", "Benchmark", "Fuzz", "Example")):
                    graph.entry_points.append(EntryPoint(node.id, "go", "test"))
                continue
            if node.id in file.startup and node.name == "init":
                kind = "init"
            elif symbols[file.package, recv, node.name] is None:
                continue
            elif node.id in file.startup and file.node.name == "main":
                kind = "main"
            elif node.name[0].isupper():
                kind = "method" if recv else "export"
            else:
                continue
            graph.entry_points.append(EntryPoint(node.id, "go", kind))

        aliases: dict[str, File | str | None] = {}
        for alias, path, line in file.imports:
            targets = packages.get(path, [])
            if not targets and not (
                file.module and (path == file.module or path.startswith(file.module + "/"))
            ):
                graph.edges.append(
                    Edge(
                        file.node.id,
                        None,
                        EdgeKind.IMPORTS,
                        EdgeStatus.EXTERNAL,
                        raw=path,
                        line=line,
                        target=path,
                    )
                )
                target: File | str | None = path
            elif len({f.package for f in targets}) != 1:
                graph.edges.append(
                    Edge(
                        file.node.id,
                        None,
                        EdgeKind.IMPORTS,
                        EdgeStatus.UNRESOLVED,
                        "missing_module",
                        path,
                        line,
                    )
                )
                target = None
            else:
                target = targets[0]
                for dest in targets:
                    graph.edges.append(
                        Edge(
                            file.node.id,
                            dest.node.id,
                            EdgeKind.IMPORTS,
                            EdgeStatus.RESOLVED,
                            raw=path,
                            line=line,
                        )
                    )
            local = alias or (target.node.name if isinstance(target, File) else path.split("/")[-1])
            if local not in (".", "_"):
                aliases[local] = None if local in aliases else target

        for call in file.calls:
            package = file.package
            reason = "attribute" if call.receiver or call.qualifier else "unknown_name"
            name = call.name
            if call.qualifier:
                imported = aliases.get(call.qualifier)
                if isinstance(imported, str):
                    graph.edges.append(
                        Edge(
                            call.owner,
                            None,
                            EdgeKind.CALLS,
                            EdgeStatus.EXTERNAL,
                            raw=call.raw,
                            line=call.line,
                            target=imported + "." + name,
                        )
                    )
                    continue
                if imported and name[:1].isupper():
                    package = imported.package
                else:
                    name = ""
            key = package, call.receiver, name
            dst = symbols.get(key)
            if (
                file.node.path.endswith("_test.go")
                and package == file.package
                and key in test_symbols
            ):
                dst = None if key in symbols else test_symbols[key]
            if name == "init":
                dst = None
            graph.edges.append(
                Edge(
                    call.owner,
                    dst.id if dst else None,
                    EdgeKind.CALLS,
                    EdgeStatus.RESOLVED if dst else EdgeStatus.UNRESOLVED,
                    None if dst else reason,
                    call.raw,
                    call.line,
                )
            )
    return graph
