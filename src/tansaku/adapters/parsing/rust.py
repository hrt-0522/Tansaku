"""Rust の構文から事実を取り出す。Cargo・ビルドスクリプト・マクロは実行しない。"""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import tree_sitter_rust
from tree_sitter import Language, Parser
from tree_sitter import Node as Syntax

from tansaku.domain.map import Node, NodeKind
from tansaku.languages.python.layout import SKIP_DIRS
from tansaku.languages.python.scope import Block, Exit, FunctionScope, Scope, Var
from tansaku.languages.rust import Call, Module, source

_LANG = Language(tree_sitter_rust.language())
_BLOCKS = {
    "if_expression": "if",
    "match_expression": "match",
    "for_expression": "for",
    "while_expression": "while",
    "loop_expression": "loop",
}


def _text(n: Syntax | None) -> str:
    return (n.text or b"").decode(errors="replace") if n else ""


def _line(n: Syntax) -> int:
    return n.start_point.row + 1


def _walk(root: Syntax, *, body: bool = False) -> Iterator[tuple[Syntax, int]]:
    stack = [(root, 0)]
    while stack:
        n, depth = stack.pop()
        yield n, depth
        if body and n.type in (
            "closure_expression",
            "function_item",
            "macro_invocation",
            "macro_definition",
            "impl_item",
            "mod_item",
        ):
            continue
        stack.extend(
            (child, depth + int(n.type in _BLOCKS)) for child in reversed(n.named_children)
        )


def _type(n: Syntax | None, receiver: str) -> str:
    while n and n.type in ("reference_type", "generic_type"):
        n = n.child_by_field_name("type")
    if not n or n.type not in ("type_identifier", "scoped_type_identifier"):
        return ""
    name = _text(n)
    return receiver if name == "Self" else name


def _parameters(fn: Syntax) -> Iterator[Syntax]:
    params = fn.child_by_field_name("parameters")
    if params:
        yield from (p for p in params.named_children if p.type in ("self_parameter", "parameter"))


@dataclass
class _Binding:
    typ: str
    factory: str = ""


def _value(value: Syntax | None, receiver: str) -> _Binding:
    if value and value.type == "struct_expression":
        return _Binding(_type(value.child_by_field_name("name"), receiver))
    if value and value.type == "call_expression":
        fn = value.child_by_field_name("function")
        if fn and fn.type == "scoped_identifier":
            path = _text(fn)
            if path.startswith("Self::"):
                path = receiver + path[4:]
            return _Binding(path.rpartition("::")[0], path)
    return _Binding("")


def _calls(fn: Syntax, owner: str, receiver: str) -> Iterator[Call]:
    body = fn.child_by_field_name("body")
    if not body:
        return
    # スコープを出たら外側の束縛に戻す。初期化式では直前の束縛が見える。
    bindings: dict[str, list[tuple[int, int, _Binding]]] = {}

    def bind(name: str, start: int, end: int, value: _Binding) -> None:
        bindings.setdefault(name, []).append((start, end, value))

    def find(name: str, at: int) -> _Binding | None:
        return next((v for a, b, v in reversed(bindings.get(name, [])) if a <= at < b), None)

    for p in _parameters(fn):
        name = "self" if p.type == "self_parameter" else _text(p.child_by_field_name("pattern"))
        typ = receiver if name == "self" else _type(p.child_by_field_name("type"), receiver)
        bind(name, 0, body.end_byte, _Binding(typ))
    for n, _ in _walk(body, body=True):
        if (
            n.type in ("let_declaration", "for_expression", "match_arm", "let_condition")
            and n.parent
        ):
            pattern = n.child_by_field_name("pattern")
            if not pattern:
                continue
            if n.type == "let_declaration" and pattern.type == "identifier":
                typ = _type(n.child_by_field_name("type"), receiver)
                value = _Binding(typ) if typ else _value(n.child_by_field_name("value"), receiver)
                bind(_text(pattern), n.end_byte, n.parent.end_byte, value)
            else:
                end = (
                    n.parent.end_byte
                    if n.type in ("let_declaration", "let_condition")
                    else n.end_byte
                )
                for part, _ in _walk(pattern):
                    if part.type == "identifier":
                        bind(_text(part), pattern.end_byte, end, _Binding(""))
        elif n.type == "macro_invocation":
            yield Call(
                owner, _text(n.child_by_field_name("macro")) + "!", _line(n), "", "rust_macro"
            )
        elif n.type == "call_expression":
            callee = n.child_by_field_name("function")
            if callee and callee.type == "generic_function":
                callee = callee.child_by_field_name("function")
            if not callee:
                continue
            if callee.type == "field_expression":
                obj = callee.child_by_field_name("value")
                field = callee.child_by_field_name("field")
                if not field:
                    continue
                method = _text(field)
                # 連鎖呼び出しの引数や構造体の値は地図に含めない。
                raw = (
                    f"{_text(obj)}.{method}"
                    if obj and obj.type in ("self", "identifier")
                    else method
                )
                bound = find(_text(obj), n.start_byte) or _value(obj, receiver)
                path = bound.typ + "::" + method if bound.typ else ""
                yield Call(owner, raw, _line(field), path, "attribute", bound.factory)
            elif callee.type in ("identifier", "scoped_identifier"):
                raw = "".join(_text(callee).split())
                name_node = callee.child_by_field_name("name") or callee
                path = raw
                if path.startswith("Self::"):
                    path = receiver + path[4:] if receiver else ""
                yield Call(owner, raw, _line(name_node), "" if find(path, n.start_byte) else path)
            else:
                yield Call(owner, "(…)", _line(callee), "", "expression")


def _uses(n: Syntax, prefix: str = "") -> Iterator[tuple[str, str]]:
    if n.type == "scoped_use_list":
        group = n.child_by_field_name("list")
        if group:
            yield from _uses(group, prefix + _text(n.child_by_field_name("path")) + "::")
    elif n.type == "use_list":
        for child in n.named_children:
            yield from _uses(child, prefix)
    elif n.type == "use_as_clause":
        yield _text(n.child_by_field_name("alias")), prefix + _text(n.child_by_field_name("path"))
    elif n.type in ("identifier", "scoped_identifier", "self"):
        path = prefix + _text(n)
        path = path.removesuffix("::self")
        yield path.split("::")[-1], path


def _entry(fn: Syntax, m: Module, method: bool, test: bool) -> str:
    if test and not method:
        return "test"
    path = Path(m.file.path)
    if (
        not method
        and not m.namespace
        and _text(fn.child_by_field_name("name")) == "main"
        and (path.name == "main.rs" or path.parent.name == "bin")
        and not any(_parameters(fn))
        and not fn.child_by_field_name("type_parameters")
    ):
        return "main"
    if any(c.type == "visibility_modifier" and _text(c) == "pub" for c in fn.named_children):
        return "method" if method else "export"
    return ""


def _items(
    root: Syntax,
    m: Module,
    modules: list[Module],
    seen: set[str],
    receiver: str = "",
    trait: str = "",
) -> None:
    attrs = []
    for n in root.named_children:
        if n.type == "attribute_item":
            attrs.append(_text(n))
            continue
        if n.type in ("line_comment", "block_comment"):
            continue
        test = "#[test]" in attrs
        custom_path = any(a.startswith("#[path") for a in attrs)
        attrs.clear()
        name = _text(n.child_by_field_name("name"))
        body = n.child_by_field_name("body")
        if n.type == "mod_item" and not custom_path:
            m.children.append((name, _line(n), body is not None))
            if body:
                child = Module(m.file, m.namespace + "." + name)
                modules.append(child)
                _items(body, child, modules, seen)
        elif n.type == "use_declaration":
            arg = n.child_by_field_name("argument")
            if arg:
                for alias, path in _uses(arg):
                    m.aliases[alias] = "" if alias in m.aliases else path
        elif n.type == "impl_item" and body:
            typ = _type(n.child_by_field_name("type"), "")
            if typ:
                _items(body, m, modules, seen, typ, _text(n.child_by_field_name("trait")))
        elif n.type == "function_item" and body:
            qualifier = "::".join(filter(None, (trait, receiver)))
            owner = ".".join(filter(None, (m.key, qualifier, name)))
            if owner in seen:
                owner += f"@{n.start_byte}"
            seen.add(owner)
            node = Node(
                owner,
                NodeKind.FUNCTION,
                name,
                m.file.path,
                _line(n),
                n.end_point.row + 1,
                m.file.id,
            )
            kind = _entry(n, m, bool(receiver), test)
            m.definitions.append((node, qualifier + "::" if qualifier else "", kind))
            if receiver and _text(n.child_by_field_name("return_type")) == "Self":
                m.returns_self.add(owner)
            m.calls.extend(_calls(n, owner, receiver))


def parse_rust(root: Path) -> list[Module]:
    parser = Parser(_LANG)
    modules: list[Module] = []
    for path in sorted(root.rglob("*.rs")):
        rel = path.relative_to(root)
        if (
            not source(rel)
            or any(p in SKIP_DIRS or p.startswith(".") for p in rel.parts[:-1])
            or path.is_symlink()
            or not path.is_file()
        ):
            continue
        tree = parser.parse(path.read_bytes()).root_node
        prefix = (
            "rust:" + rel.with_suffix("").as_posix().replace("%", "%25").replace(".", "%2E") + ".rs"
        )
        m = Module(
            Node(prefix, NodeKind.MODULE, path.stem, rel.as_posix(), 1, tree.end_point.row + 1)
        )
        modules.append(m)
        if tree.has_error:
            m.error = next((_line(n) for n, _ in _walk(tree) if n.is_error or n.is_missing), 1)
            continue
        _items(tree, m, modules, set())
    return modules


def scopes(data: bytes) -> dict[tuple[int, int, str], Scope]:
    result: dict[tuple[int, int, str], Scope] = {}
    for fn, _ in _walk(Parser(_LANG).parse(data).root_node):
        if fn.type != "function_item":
            continue
        name = _text(fn.child_by_field_name("name"))
        start, end = _line(fn), fn.end_point.row + 1
        scope = FunctionScope(name, start, end)
        result[start, end, name] = scope
        for p in _parameters(fn):
            param = (
                "self" if p.type == "self_parameter" else _text(p.child_by_field_name("pattern"))
            )
            scope.params.append(Var(param, "param", _line(p), _text(p.child_by_field_name("type"))))
        body = fn.child_by_field_name("body")
        if not body:
            continue
        for n, depth in _walk(body, body=True):
            line = _line(n)
            if n.type in _BLOCKS:
                label = _text(n).split("\n")[0].split("{")[0].strip()[:80]
                scope.blocks.append(Block(_BLOCKS[n.type], line, n.end_point.row + 1, depth, label))
            elif n.type == "return_expression":
                scope.returns.append(line)
                scope.exits.append(Exit("return", line, _text(n).split("\n")[0][:80], depth))
    return result
