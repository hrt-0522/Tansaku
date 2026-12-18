"""TS / TSX を文法だけで読む。対象の設定・パッケージは開かない。"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import tree_sitter_typescript as grammar
from tree_sitter import Language, Parser
from tree_sitter import Node as Syntax

from tansaku.domain.map import Node, NodeKind
from tansaku.languages.python.layout import SKIP_DIRS
from tansaku.languages.python.scope import Block, ClassScope, Exit, FunctionScope, Scope, Var
from tansaku.languages.typescript import Call, Import, Module, source

_TS = Language(grammar.language_typescript())
_TSX = Language(grammar.language_tsx())
_FUNCTIONS = {"function_declaration", "generator_function_declaration", "method_definition"}
_VALUES = {"arrow_function", "function_expression", "generator_function"}
_CLASSES = {"class_declaration", "abstract_class_declaration"}


def _text(n: Syntax | None) -> str:
    return (n.text or b"").decode(errors="replace") if n else ""


def _field(n: Syntax, key: str) -> str:
    return _text(n.child_by_field_name(key))


def _line(n: Syntax) -> int:
    return n.start_point.row + 1


def _import(n: Syntax) -> Import:
    imp = Import(_field(n, "source")[1:-1], _line(n), {})
    for clause in n.named_children:
        if clause.type != "import_clause":
            continue
        for item in clause.named_children:
            if item.type == "identifier":
                imp.names[_text(item)] = "default"
            elif item.type == "namespace_import":
                imp.names[_text(item.named_children[-1])] = "*"
            elif item.type == "named_imports":
                for spec in item.named_children:
                    if spec.type == "import_specifier" and spec.children[0].type != "type":
                        name = _field(spec, "name")
                        imp.names[_field(spec, "alias") or name] = name
    return imp


def _definition(n: Syntax) -> tuple[str, NodeKind] | None:
    if n.type in _CLASSES:
        return _field(n, "name"), NodeKind.CLASS
    if n.type in _FUNCTIONS:
        return _field(n, "name"), NodeKind.FUNCTION
    if n.type in ("variable_declarator", "public_field_definition"):
        value = n.child_by_field_name("value")
        if value and value.type in _VALUES:
            return _field(n, "name"), NodeKind.FUNCTION
    if n.type in _VALUES | {"class"} and n.parent and n.parent.type == "export_statement":
        kind = NodeKind.CLASS if n.type == "class" else NodeKind.FUNCTION
        return _field(n, "name") or "default", kind
    return None


def _walk(root: Syntax) -> Iterator[Syntax]:
    stack = [root]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.named_children))


def _call(owner: str, n: Syntax) -> Call | None:
    construct = n.type == "new_expression"
    jsx = n.type.startswith("jsx_")
    fn = n.child_by_field_name("name" if jsx else "constructor" if construct else "function")
    raw = _text(fn)
    if not fn or (jsx and not raw[:1].isupper()):
        return None
    obj = fn.child_by_field_name("object")
    receiver = _field(obj, "constructor") if obj and obj.type == "new_expression" else _text(obj)
    return Call(owner, _line(fn), raw, receiver, construct)


def _read(path: str, root: Syntax) -> Module:
    # 拡張子の前の点を逃がす。app.ts の関数 ts と app.ts.ts は別の点。
    stem, ext = path.rsplit(".", 1)
    key = stem.replace("%", "%25").replace(".", "%2E")
    module = Node(f"ts:{key}.{ext}", NodeKind.MODULE, path, path, 1, root.end_point.row + 1)
    mod = Module(module)
    if root.has_error:
        mod.error = next((_line(n) for n in _walk(root) if n.is_error or n.is_missing), 1)
        return mod
    ids: set[str] = set()
    stack = [(root, module.id)]
    while stack:
        n, owner = stack.pop()
        if n.type == "import_statement":
            if not any(c.type == "type" for c in n.children):
                mod.imports.append(_import(n))
            continue
        if n.type == "export_statement" and not n.child_by_field_name("source"):
            for clause in n.named_children:
                if clause.type == "export_clause":
                    for spec in clause.named_children:
                        name = _field(spec, "name")
                        mod.exports[_field(spec, "alias") or name] = name
                elif clause.type == "identifier":
                    mod.exports["default"] = _text(clause)
        definition = _definition(n)
        if definition:
            name, kind = definition
            ident = f"{owner}.{name}"
            if ident in ids:
                ident += f"@{n.start_byte}"
            ids.add(ident)
            mod.definitions.append(
                Node(ident, kind, name, path, _line(n), n.end_point.row + 1, owner)
            )
            parent = n.parent
            if parent and parent.type in ("lexical_declaration", "variable_declaration"):
                parent = parent.parent
            if parent and parent.type == "export_statement":
                mod.exports[
                    "default" if any(c.type == "default" for c in parent.children) else name
                ] = name
            if name.startswith("#") or any(
                c.type == "accessibility_modifier" and _text(c) in ("private", "protected")
                for c in n.named_children
            ):
                mod.hidden.add(ident)
            owner = ident
        elif n.type == "arrow_function" and n.child_by_field_name("parameter"):
            mod.bindings[owner, _field(n, "parameter")] = ""
        elif n.type == "variable_declarator":
            value = n.child_by_field_name("value")
            mod.bindings[owner, _field(n, "name")] = (
                _field(value, "constructor") if value and value.type == "new_expression" else ""
            )
        elif n.type in ("required_parameter", "optional_parameter"):
            mod.bindings[owner, _field(n, "pattern")] = ""
        elif n.type in (
            "call_expression",
            "new_expression",
            "jsx_opening_element",
            "jsx_self_closing_element",
        ):
            call = _call(owner, n)
            if call:
                mod.calls.append(call)
        stack.extend((child, owner) for child in reversed(n.named_children))
    return mod


def parse_typescript(root: Path) -> dict[str, Module]:
    modules = {}
    for file in sorted(root.rglob("*.ts*")):
        rel = file.relative_to(root)
        if (
            not source(rel)
            or file.is_symlink()
            or not file.is_file()
            or any(part in SKIP_DIRS or part.startswith(".") for part in rel.parts[:-1])
        ):
            continue
        path = rel.as_posix()
        tree = Parser(_TSX if path.endswith(".tsx") else _TS).parse(file.read_bytes())
        modules[path] = _read(path, tree.root_node)
    return modules


def scopes(data: bytes, tsx: bool) -> dict[tuple[int, int, str], Scope]:
    """同じ行にクラスとメソッドがあっても、名前まで照合する。"""
    root = Parser(_TSX if tsx else _TS).parse(data).root_node
    out: dict[tuple[int, int, str], Scope] = {}
    for n in _walk(root):
        definition = _definition(n)
        if not definition:
            continue
        name, kind = definition
        start, end = _line(n), n.end_point.row + 1
        if kind == NodeKind.CLASS:
            out[start, end, name] = ClassScope(name, start, end)
            continue
        fn = n.child_by_field_name("value") or n
        scope = FunctionScope(name, start, end)
        out[start, end, name] = scope
        params = fn.child_by_field_name("parameters")
        single = fn.child_by_field_name("parameter")
        for p in params.named_children if params else [single] if single else []:
            pattern = _field(p, "pattern") or _text(p)
            scope.params.append(
                Var(
                    pattern,
                    "param",
                    _line(p),
                    _field(p, "type").lstrip(": ") or None,
                    _field(p, "value") or None,
                )
            )
        body = fn.child_by_field_name("body")
        if not body:
            continue
        variables = {v.name: v for v in scope.params}
        stack = [(body, 0)]
        while stack:
            child, depth = stack.pop()
            if child.type in _VALUES or _definition(child):
                continue
            line = _line(child)
            if child.type == "variable_declarator":
                var = Var(_field(child, "name"), "assign", line, assigned=[line])
                variables[var.name] = var
                scope.locals.append(var)
            elif (
                child.type == "identifier"
                and _text(child) in variables
                and (not child.parent or child.parent.child_by_field_name("name") != child)
            ):
                variables[_text(child)].used.append(line)
            if child.type in ("return_statement", "throw_statement") or (
                child == body and body.type != "statement_block"
            ):
                exit_kind = "throw" if child.type == "throw_statement" else "return"
                scope.exits.append(Exit(exit_kind, line, _text(child).split("\n")[0][:80], depth))
                if exit_kind == "return":
                    scope.returns.append(line)
            if child.type in (
                "if_statement",
                "for_statement",
                "while_statement",
                "switch_statement",
            ):
                label = _text(child).split("\n")[0].split("{")[0].strip()[:80]
                scope.blocks.append(
                    Block(child.type.split("_")[0], line, child.end_point.row + 1, depth, label)
                )
                depth += 1
            stack.extend((c, depth) for c in reversed(child.named_children))
    return out
