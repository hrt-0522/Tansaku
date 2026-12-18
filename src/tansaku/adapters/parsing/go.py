"""Go の構文だけを読む。go コマンドや generate、依存の取得は不要。"""

import re
from collections.abc import Iterator
from pathlib import Path

import tree_sitter_go
from tree_sitter import Language, Parser
from tree_sitter import Node as Syntax

from tansaku.domain.map import Node, NodeKind
from tansaku.languages.go import Call, File, source
from tansaku.languages.python.layout import SKIP_DIRS
from tansaku.languages.python.scope import Block, Exit, FunctionScope, Scope, Var

_LANG = Language(tree_sitter_go.language())
_DEFS = {"function_declaration", "method_declaration"}
_BLOCKS = {
    "if_statement": "if",
    "for_statement": "for",
    "expression_switch_statement": "switch",
    "type_switch_statement": "switch",
    "select_statement": "select",
}


def _text(n: Syntax | None) -> str:
    return (n.text or b"").decode(errors="replace") if n else ""


def _line(n: Syntax) -> int:
    return n.start_point.row + 1


def _walk(root: Syntax) -> Iterator[tuple[Syntax, int]]:
    stack = [(root, 0)]
    while stack:
        n, depth = stack.pop()
        yield n, depth
        if n.type != "func_literal":
            stack.extend(
                (child, depth + int(n.type in _BLOCKS)) for child in reversed(n.named_children)
            )


def _type(n: Syntax | None) -> str:
    while n and n.type in (
        "pointer_type",
        "generic_type",
        "parenthesized_expression",
        "composite_literal",
    ):
        n = n.named_child(0)
    return _text(n) if n and n.type in ("type_identifier", "qualified_type") else ""


def _literal(n: Syntax | None) -> str:
    if n and n.type == "unary_expression" and _text(n.child_by_field_name("operator")) == "&":
        n = n.child_by_field_name("operand")
    return _type(n) if n and n.type == "composite_literal" else ""


def _parameters(fn: Syntax, field: str) -> Iterator[Syntax]:
    params = fn.child_by_field_name(field)
    if params:
        yield from (p for p in params.named_children if p.type.endswith("parameter_declaration"))


type Bindings = dict[str, tuple[str, int, int]]


def _bindings(fn: Syntax, body: Syntax) -> Bindings:
    # 同一関数内で複数回宣言された名前は、ブロックをまたいで推定しない。
    result: Bindings = {}

    def bind(name: Syntax, typ: str) -> None:
        key = _text(name)
        scope = name.parent
        while scope and scope.type not in (
            "block",
            "if_statement",
            "for_statement",
            "expression_case",
            "type_case",
            "communication_case",
            "expression_switch_statement",
            "type_switch_statement",
        ):
            scope = scope.parent
        if scope is None:
            scope = body
        result[key] = ("" if key in result else typ, name.end_byte, scope.end_byte)

    for field in ("receiver", "parameters", "result"):
        for p in _parameters(fn, field):
            for name in p.children_by_field_name("name"):
                bind(name, _type(p.child_by_field_name("type")))
    for n, _ in _walk(body):
        if n.type in ("var_spec", "const_spec", "type_spec"):
            for name in n.children_by_field_name("name"):
                bind(name, _type(n.child_by_field_name("type")))
        elif n.type in ("short_var_declaration", "range_clause", "type_switch_statement"):
            left = n.child_by_field_name("left") or n.child_by_field_name("alias")
            right = n.child_by_field_name("right")
            if left:
                typ = (
                    _literal(right.named_child(0))
                    if right and right.named_child_count == 1 and n.type == "short_var_declaration"
                    else ""
                )
                for name in left.named_children:
                    bind(name, typ)
    return result


def _call(owner: str, fn: Syntax, bindings: Bindings) -> Call:
    raw = _text(fn)
    call = Call(owner, raw, _line(fn), "")
    if fn.type == "identifier" and raw not in bindings:
        call.name = raw
    elif fn.type == "selector_expression":
        operand = fn.child_by_field_name("operand")
        key = _text(operand)
        typ = _literal(operand)
        if operand and operand.type == "identifier":
            if key not in bindings:
                call.qualifier = key
            else:
                value, start, end = bindings[key]
                if start <= fn.start_byte < end:
                    typ = value
        if typ or call.qualifier:
            call.name = _text(fn.child_by_field_name("field"))
            if typ:
                call.qualifier, _, call.receiver = typ.rpartition(".")
    return call


def _read(root: Syntax, path: str, import_path: str, module: str) -> File:
    clause = next((n for n in root.named_children if n.type == "package_clause"), None)
    package = _text(clause.named_child(0)) if clause else ""
    prefix = "go:" + path.replace("%", "%25").removesuffix(".go").replace(".", "%2E") + ".go"
    file = File(
        Node(prefix, NodeKind.MODULE, package, path, 1, root.end_point.row + 1), import_path, module
    )
    if root.has_error or not package:
        file.error = next((_line(n) for n, _ in _walk(root) if n.is_error or n.is_missing), 1)
        return file
    seen: set[str] = set()
    for n in root.named_children:
        if n.type == "import_declaration":
            for spec, _ in _walk(n):
                if spec.type == "import_spec":
                    alias = _text(spec.child_by_field_name("name"))
                    value = _text(spec.child_by_field_name("path"))[1:-1]
                    file.imports.append((alias, value, _line(spec)))
        if n.type not in _DEFS and n.type != "var_declaration":
            continue
        owner = prefix
        body = n
        bindings: Bindings = {}
        if n.type in _DEFS:
            name = _text(n.child_by_field_name("name"))
            recv = next(
                (_type(p.child_by_field_name("type")) for p in _parameters(n, "receiver")), ""
            )
            if n.type == "method_declaration" and not recv:
                continue
            owner = ".".join(filter(None, (prefix, recv, name)))
            if owner in seen:
                owner += f"@{n.start_byte}"
            seen.add(owner)
            node = Node(owner, NodeKind.FUNCTION, name, path, _line(n), n.end_point.row + 1, prefix)
            file.definitions.append((node, recv))
            block = n.child_by_field_name("body")
            if not block:
                continue
            if (
                not recv
                and name in ("main", "init")
                and not any(_parameters(n, "parameters"))
                and not n.child_by_field_name("result")
                and not n.child_by_field_name("type_parameters")
            ):
                file.startup.add(owner)
            body = block
            bindings = _bindings(n, body)
        for child, _ in _walk(body):
            if child.type == "call_expression":
                fn = child.child_by_field_name("function")
                if fn:
                    file.calls.append(_call(owner, fn, bindings))
    return file


def parse_go(root: Path) -> list[File]:
    modules: dict[Path, str] = {}
    paths = []
    for p in root.rglob("*"):
        rel = p.relative_to(root)
        if (
            not source(rel)
            or any(part in SKIP_DIRS or part.startswith(".") for part in rel.parts[:-1])
            or p.is_symlink()
            or not p.is_file()
        ):
            continue
        if p.name == "go.mod":
            match = re.search(r"(?m)^[ \t]*module[ \t]+([^\s]+)", p.read_text(errors="replace"))
            modules[rel.parent] = match[1].strip('"') if match else ""
        else:
            paths.append(rel)
    parser = Parser(_LANG)
    files = []
    for path in sorted(paths):
        base = next((d for d in path.parents if d in modules), None)
        spec = (
            "/".join((modules[base], *path.parent.relative_to(base).parts))
            if base is not None and modules[base]
            else ""
        )
        files.append(
            _read(
                parser.parse((root / path).read_bytes()).root_node,
                path.as_posix(),
                spec,
                modules[base] if base is not None else "",
            )
        )
    return files


def scopes(data: bytes) -> dict[tuple[int, int, str], Scope]:
    result: dict[tuple[int, int, str], Scope] = {}
    for fn in Parser(_LANG).parse(data).root_node.named_children:
        if fn.type not in _DEFS:
            continue
        name = _text(fn.child_by_field_name("name"))
        start, end = _line(fn), fn.end_point.row + 1
        scope = FunctionScope(name, start, end)
        result[start, end, name] = scope
        for p in _parameters(fn, "parameters"):
            for param in p.children_by_field_name("name"):
                scope.params.append(
                    Var(_text(param), "param", _line(p), _text(p.child_by_field_name("type")))
                )
        body = fn.child_by_field_name("body")
        if not body:
            continue
        for n, depth in _walk(body):
            line = _line(n)
            if n.type in _BLOCKS:
                label = _text(n).split("\n")[0].split("{")[0].strip()[:80]
                scope.blocks.append(Block(_BLOCKS[n.type], line, n.end_point.row + 1, depth, label))
            elif n.type == "return_statement":
                scope.returns.append(line)
                scope.exits.append(Exit("return", line, _text(n).split("\n")[0][:80], depth))
    return result
