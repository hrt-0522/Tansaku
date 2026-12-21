"""関数・クラスの中身を tree-sitter で取り出す（Issue #131、ADR 0048）。対象のコードは動かさない。

1 つのファイルの文と、定義の行の範囲を受け取り、その定義の中だけを読む。
- 関数：引数（型注釈・既定値）、中で作る変数（作り方つき）、self の属性を書く行と読む行、return の行
- クラス：クラスの属性、メソッドで self に入れる属性（入れるメソッドと行、読む行）
"""

from __future__ import annotations

import hashlib
import re
import threading
from collections import OrderedDict
from collections.abc import Iterator

import tree_sitter_python
from tree_sitter import Language, Node, Parser, Tree

from tansaku.adapters.parsing import constant_filenames
from tansaku.adapters.parsing.go import scopes as go_scopes
from tansaku.adapters.parsing.rust import scopes as rust_scopes
from tansaku.adapters.parsing.typescript import scopes as ts_scopes
from tansaku.languages.python.scope import (
    AttrUse,
    Block,
    ClassScope,
    Exit,
    FunctionScope,
    InstanceAttr,
    Scope,
    SetIn,
    Var,
)

_LANG = Language(tree_sitter_python.language())
_DEFS = ("function_definition", "class_definition")
_NEW_SCOPE = ("function_definition", "class_definition", "lambda")
_COMPREHENSIONS = (
    "list_comprehension",
    "set_comprehension",
    "dictionary_comprehension",
    "generator_expression",
)


def _text(n: Node | None) -> str:
    return n.text.decode("utf-8", "replace") if n is not None and n.text is not None else ""


def _line(n: Node) -> int:
    return n.start_point[0] + 1


def _walk(n: Node) -> Iterator[Node]:
    yield n
    for c in n.children:
        yield from _walk(c)


def _targets(n: Node | None) -> Iterator[Node]:
    """代入の左辺から、名前（identifier）と属性（attribute）を出す。"""
    if n is None:
        return
    if n.type in ("identifier", "attribute"):
        yield n
    elif n.type in (
        "pattern_list",
        "tuple_pattern",
        "list_pattern",
        "tuple",
        "list",
        "parenthesized_expression",
        "list_splat_pattern",
        "as_pattern_target",
    ):
        for c in n.named_children:
            yield from _targets(c)


def _find(root: Node, start: int, end: int) -> Node | None:
    """行の範囲に合う定義。地図の行は decorator から始まることもあるので、終わりの行で合わせる。

    探す範囲にかかる節だけをたどる（全部の節はたどらない。Issue #218）。
    """
    best: Node | None = None
    stack = [root]
    while stack:
        n = stack.pop()
        if n.end_point[0] + 1 < start or _line(n) > end:
            continue
        if (
            n.type in _DEFS
            and n.end_point[0] + 1 == end
            and start <= _line(n) <= end
            and (best is None or _line(n) < _line(best))
        ):
            best = n
        stack.extend(n.children)
    return best


class _Collector:
    """関数の中の、名前に値を入れる所と読む所を集める。"""

    def __init__(self, self_name: str | None) -> None:
        self.self_name = self_name
        self.vars: dict[str, Var] = {}
        self.outer: set[str] = set()
        self.binding: set[int] = set()  # 値を入れる側の identifier（node.id）
        self.attrs: dict[str, AttrUse] = {}
        self.attr_set: set[int] = set()
        self.returns: list[int] = []

    def bind(self, n: Node | None, kind: str, annotation: str | None = None) -> None:
        for t in _targets(n):
            if t.type == "attribute":
                self._attr_bind(t)
                continue
            self.binding.add(t.id)
            name = _text(t)
            v = self.vars.get(name)
            if v is None:
                v = self.vars[name] = Var(name, kind, _line(t), annotation=annotation)
            elif annotation and not v.annotation:
                v.annotation = annotation
            if v.kind not in ("param", "*args", "**kwargs") or _line(t) != v.line:
                v.assigned.append(_line(t))

    def _attr_bind(self, t: Node) -> None:
        obj = t.child_by_field_name("object")
        if obj is not None and obj.type == "identifier" and _text(obj) == self.self_name:
            self.attr_set.add(t.id)
            name = _text(t.child_by_field_name("attribute"))
            self.attrs.setdefault(name, AttrUse(name)).assigned.append(_line(t))

    def bindings(self, block: Node | None) -> None:
        """値を入れる所。中の関数・クラスは名前だけ入れて、中へは入らない。"""
        if block is None:
            return
        for n in block.children:
            self._stmt(n)

    def _stmt(self, n: Node) -> None:
        t = n.type
        if t == "decorated_definition":
            d = n.child_by_field_name("definition")
            if d is not None:
                self._stmt(d)
            return
        if t in _DEFS:
            name = n.child_by_field_name("name")
            if name is not None:
                self.binding.add(name.id)
                kind = "def" if t == "function_definition" else "class"
                self.vars.setdefault(_text(name), Var(_text(name), kind, _line(name)))
                self.vars[_text(name)].assigned.append(_line(name))
            return
        if t in ("lambda", *_COMPREHENSIONS):
            return
        if t in ("global_statement", "nonlocal_statement"):
            self.outer.update(_text(c) for c in n.named_children if c.type == "identifier")
            return
        if t == "return_statement":
            self.returns.append(_line(n))
        elif t == "assignment":
            ann = n.child_by_field_name("type")
            right = n.child_by_field_name("right")
            left = n.child_by_field_name("left")
            if right is not None or ann is None:
                self.bind(left, "assign", _text(ann) or None)
            elif left is not None and left.type == "identifier":
                # `x: int` だけ（値なし）は、名前を出すが値を入れた行にしない
                self.binding.add(left.id)
                self.vars.setdefault(
                    _text(left), Var(_text(left), "assign", _line(left), annotation=_text(ann))
                )
            elif left is not None and left.type == "attribute":
                self._attr_bind(left)
        elif t == "augmented_assignment":
            self.bind(n.child_by_field_name("left"), "assign")
        elif t == "for_statement":
            self.bind(n.child_by_field_name("left"), "for")
        elif t == "with_item":
            v = n.child_by_field_name("value")
            if v is not None and v.type == "as_pattern":
                self.bind(v.child_by_field_name("alias"), "with")
        elif t == "except_clause":
            for c in n.children:
                if c.type == "as_pattern":
                    self.bind(c.child_by_field_name("alias"), "except")
        elif t == "named_expression":
            self.bind(n.child_by_field_name("name"), "walrus")
        elif t in ("import_statement", "import_from_statement"):
            for c in n.children_by_field_name("name"):
                if c.type == "aliased_import":
                    self.bind(c.child_by_field_name("alias"), "import")
                elif c.type == "dotted_name" and c.named_children:
                    self.bind(c.named_children[0], "import")
            return
        for c in n.children:
            self._stmt(c)

    def uses(self, block: Node | None) -> None:
        """読む所。中の関数も見る（外の変数を読むことがある）。"""
        if block is None:
            return
        for n in _walk(block):
            if n.type == "attribute":
                obj = n.child_by_field_name("object")
                if (
                    n.id not in self.attr_set
                    and obj is not None
                    and obj.type == "identifier"
                    and _text(obj) == self.self_name
                ):
                    name = _text(n.child_by_field_name("attribute"))
                    self.attrs.setdefault(name, AttrUse(name)).used.append(_line(n))
                continue
            if n.type != "identifier" or n.id in self.binding or _not_a_read(n):
                continue
            v = self.vars.get(_text(n))
            if v is not None:
                v.used.append(_line(n))


def _not_a_read(n: Node) -> bool:
    p = n.parent
    if p is None:
        return False
    if p.type == "attribute" and p.child_by_field_name("attribute") == n:
        return True
    if p.type == "keyword_argument" and p.child_by_field_name("name") == n:
        return True
    if p.type in _DEFS and p.child_by_field_name("name") == n:
        return True
    return p.type in ("dotted_name", "aliased_import", "global_statement", "nonlocal_statement")


def _params(node: Node) -> list[Var]:
    out: list[Var] = []
    ps = node.child_by_field_name("parameters")
    if ps is None:
        return out
    for p in ps.named_children:
        t = p.type
        if t == "identifier":
            out.append(Var(_text(p), "param", _line(p)))
        elif t in ("list_splat_pattern", "dictionary_splat_pattern"):
            kind = "*args" if t == "list_splat_pattern" else "**kwargs"
            ident = next((c for c in p.named_children if c.type == "identifier"), None)
            if ident is not None:
                out.append(Var(_text(ident), kind, _line(ident)))
        elif t == "typed_parameter":
            inner = p.named_children[0] if p.named_children else None
            ann = _text(p.child_by_field_name("type")) or None
            if inner is None:
                continue
            if inner.type == "identifier":
                out.append(Var(_text(inner), "param", _line(inner), annotation=ann))
            else:
                kind = "*args" if inner.type == "list_splat_pattern" else "**kwargs"
                ident = next((c for c in inner.named_children if c.type == "identifier"), None)
                if ident is not None:
                    out.append(Var(_text(ident), kind, _line(ident), annotation=ann))
        elif t in ("default_parameter", "typed_default_parameter"):
            name = p.child_by_field_name("name")
            if name is not None:
                out.append(
                    Var(
                        _text(name),
                        "param",
                        _line(name),
                        annotation=_text(p.child_by_field_name("type")) or None,
                        default=_text(p.child_by_field_name("value")) or None,
                    )
                )
    return out


def _function(node: Node) -> FunctionScope:
    params = _params(node)
    first = params[0].name if params and params[0].kind == "param" else None
    self_name = first if _is_method(node) else None
    col = _Collector(self_name)
    for p in params:
        col.vars[p.name] = p
        ident = _param_ident(node, p.name)
        if ident is not None:
            col.binding.add(ident.id)
    body = node.child_by_field_name("body")
    col.bindings(body)
    col.uses(body)
    params_out = [col.vars[p.name] for p in params]
    names = {p.name for p in params}
    local = [v for v in col.vars.values() if v.name not in names]
    for v in (*params_out, *local):
        v.assigned = sorted(set(v.assigned))
        v.used = sorted(set(v.used))
    local.sort(key=lambda v: (v.line, v.name))
    blocks, exits = _outline(body)
    attrs = sorted(col.attrs.values(), key=lambda a: a.name)
    for a in attrs:
        a.assigned = sorted(set(a.assigned))
        a.used = sorted(set(a.used))
    return FunctionScope(
        name=_text(node.child_by_field_name("name")),
        line=_line(node),
        line_end=node.end_point[0] + 1,
        params=params_out,
        locals=local,
        attrs=attrs,
        returns=sorted(set(col.returns)),
        blocks=blocks,
        exits=exits,
    )


_BLOCKS = {
    "if_statement": "if",
    "elif_clause": "elif",
    "else_clause": "else",
    "for_statement": "for",
    "while_statement": "while",
    "with_statement": "with",
    "try_statement": "try",
    "except_clause": "except",
    "except_group_clause": "except",
    "finally_clause": "finally",
    "match_statement": "match",
    "case_clause": "case",
}
# 元の文と同じ字下げに書く節（if の elif・else、try の except・finally など）
_CLAUSES = frozenset(
    {"elif_clause", "else_clause", "except_clause", "except_group_clause", "finally_clause"}
)
_EXITS = {"return_statement": "return", "raise_statement": "raise", "yield": "yield"}
_LABEL = 80


def _head(n: Node) -> str:
    """分かれ道は本文の前まで、出口は文全体を、1 行にまとめる（Issue #202）。80 字を超えたら … で切る。"""
    # 分かれ道の頭は、本文（block）の前の「:」まで。「:」の後ろの注釈は入れない
    colons = [c.end_byte for c in n.children if c.type == ":"]
    has_body = any(c.type == "block" for c in n.children)
    end = colons[-1] if has_body and colons else n.end_byte
    raw = n.text[: end - n.start_byte] if n.text is not None else b""
    text = " ".join(x.strip() for x in raw.decode("utf-8", "replace").splitlines() if x.strip())
    text = re.sub(r"([(\[{])\s+", r"\1", text)
    text = re.sub(r",?\s+([)\]}])", r"\1", text)
    if text.endswith(":"):
        text = text[:-1].rstrip()
    return text if len(text) <= _LABEL else text[: _LABEL - 1] + "…"


def _outline(body: Node | None) -> tuple[list[Block], list[Exit]]:
    """関数の本文の分かれ道と出口を、上から順に。中の関数・クラス・lambda には入らない。

    深さは元のコードの字下げどおり：elif・else・except・finally は元の文と同じ段、
    case は match より 1 段深い（Issue #200）。
    """
    blocks: list[Block] = []
    exits: list[Exit] = []

    def visit(n: Node, depth: int) -> None:
        for c in n.children:
            if c.type in _NEW_SCOPE or c.type == "decorated_definition":
                continue
            kind = _BLOCKS.get(c.type)
            if kind is not None:
                # 節は元の文の子として 1 段深く訪ねられるので、1 段戻す
                at = depth - 1 if c.type in _CLAUSES else depth
                blocks.append(Block(kind, _line(c), c.end_point[0] + 1, at, _head(c)))
                visit(c, at + 1)
                continue
            exit_kind = _EXITS.get(c.type) if c.is_named else None  # yield は字句にも同じ名前がある
            if exit_kind is not None:
                exits.append(Exit(exit_kind, _line(c), _head(c), depth))
            visit(c, depth)

    if body is not None:
        visit(body, 0)
    return blocks, exits


def _param_ident(node: Node, name: str) -> Node | None:
    ps = node.child_by_field_name("parameters")
    if ps is None:
        return None
    for n in _walk(ps):
        if n.type == "identifier" and _text(n) == name:
            p = n.parent
            if p is not None and p.type == "type":
                continue
            return n
    return None


def _is_method(node: Node) -> bool:
    p = node.parent
    if p is not None and p.type == "decorated_definition":
        p = p.parent
    return (
        p is not None
        and p.type == "block"
        and p.parent is not None
        and (p.parent.type == "class_definition")
    )


def _class(node: Node) -> ClassScope:
    body = node.child_by_field_name("body")
    bases = node.child_by_field_name("superclasses")
    out = ClassScope(
        name=_text(node.child_by_field_name("name")),
        line=_line(node),
        line_end=node.end_point[0] + 1,
        bases=[_text(b) for b in bases.named_children] if bases is not None else [],
    )
    if body is None:
        return out
    class_vars: dict[str, Var] = {}
    attrs: dict[str, InstanceAttr] = {}
    methods: list[Node] = []
    for st in body.named_children:
        if st.type == "decorated_definition":
            d = st.child_by_field_name("definition")
            if d is not None and d.type == "function_definition":
                methods.append(d)
        elif st.type == "function_definition":
            methods.append(st)
        elif st.type == "expression_statement":
            for asg in st.named_children:
                if asg.type != "assignment":
                    continue
                left = asg.child_by_field_name("left")
                if left is None or left.type != "identifier":
                    continue
                name = _text(left)
                v = class_vars.setdefault(
                    name,
                    Var(
                        name, "assign", _line(left), _text(asg.child_by_field_name("type")) or None
                    ),
                )
                v.assigned.append(_line(left))
    for m in methods:
        f = _function(m)
        if not f.params or f.params[0].kind != "param":
            continue
        for st in _walk(m):
            if st.type != "assignment":
                continue
            left = st.child_by_field_name("left")
            ann = _text(st.child_by_field_name("type")) or None
            for t in _targets(left):
                obj = t.child_by_field_name("object") if t.type == "attribute" else None
                if obj is not None and _text(obj) == f.params[0].name:
                    name = _text(t.child_by_field_name("attribute"))
                    ia = attrs.setdefault(name, InstanceAttr(name))
                    if ann and not ia.annotation:
                        ia.annotation = ann
        for a in f.attrs:
            if a.assigned:
                ia = attrs.setdefault(a.name, InstanceAttr(a.name))
                ia.set_in += [SetIn(line, f.name) for line in a.assigned]
    for m in methods:
        f = _function(m)
        for a in f.attrs:
            if a.name in attrs:
                attrs[a.name].used += a.used
    for ia in attrs.values():
        ia.set_in.sort(key=lambda s: s.line)
        ia.used = sorted(set(ia.used))
    out.class_vars = sorted(class_vars.values(), key=lambda v: v.line)
    out.attrs = sorted(
        (a for a in attrs.values() if a.set_in), key=lambda a: (a.set_in[0].line, a.name)
    )
    return out


_SEEN_MAX = 4096  # 覚えておく答えの数（古いものから捨てる）
_TREES_MAX = 32  # スレッドごとに覚えておく構文木の数


def _header_key(node: Node) -> tuple[str, Node] | None:
    """添字か get の第 1 引数に直接書かれたキーと、読み書きする相手。"""
    if node.type == "subscript":
        target = node.child_by_field_name("value")
        keys = node.children_by_field_name("subscript")
        if len(keys) != 1:
            return None
        key = keys[0]
    elif node.type == "call":
        fn = node.child_by_field_name("function")
        args = node.child_by_field_name("arguments")
        if fn is None or args is None or _text(fn.child_by_field_name("attribute")) != "get":
            return None
        target = fn.child_by_field_name("object")
        if not args.named_children:
            return None
        key = args.named_children[0]
    else:
        return None
    if key.type != "string":
        return None
    return _text(target), key


def _http_headers(node: Node, source: str) -> tuple[set[str], str]:
    body = node.child_by_field_name("body")
    if body is None:
        return set(), source
    col = _Collector(None)
    col.bindings(body)
    receivers = set()
    for param in _params(node):
        if param.kind != "param" or param.name in col.vars or param.name in col.outer:
            continue
        if param.annotation in ("Request", "Response") or (
            param.annotation is None and param.name in ("request", "response")
        ):
            receivers.add(f"{param.name}.headers")
        elif param.annotation in ("Headers", "MutableHeaders"):
            receivers.add(param.name)

    # 抜粋内で headers 自体に別の値を代入していたら、その相手は使わない。
    keys = []
    masked = bytearray(source.encode())

    def hide(part: Node) -> None:
        masked[part.start_byte : part.end_byte] = b" " * (part.end_byte - part.start_byte)

    # 先頭のコメントは block の前に置かれることがある。
    for child in node.named_children:
        if child.type == "comment":
            hide(child)

    todo = [(body, True)]
    while todo:
        part, local = todo.pop()
        if part.type == "comment":
            hide(part)
            continue
        if part.type in (*_NEW_SCOPE, *_COMPREHENSIONS, "decorated_definition"):
            local = False
        if local and part.type in ("assignment", "augmented_assignment", "for_statement"):
            for target in _targets(part.child_by_field_name("left")):
                receivers.discard(_text(target))
        if pair := _header_key(part):
            keys.append((*pair, local))
        todo.extend((child, local) for child in part.named_children)
    headers = set()
    for receiver, key, local in keys:
        if receiver in receivers:
            # 章全体の部分文字列検索で別のステップにも通らないようにする。
            hide(key)
            match = re.fullmatch(r"""(["'])([A-Za-z0-9][A-Za-z0-9_-]*)\1""", _text(key))
            if local and match:
                headers.add(match[2])
    return headers, masked.decode()


class TreeSitterScopeReader:
    """構文解析器はスレッドごとに持つ。1 つを同時に使うと落ちる（Issue #180）。"""

    def __init__(self) -> None:
        self._local = threading.local()
        # （中身・範囲）ごとの答え。同じ中身なら同じ答えなので、章を開くたびに読み直さない（Issue #218）
        self._seen: OrderedDict[tuple[bytes, int, int], Scope | None] = OrderedDict()
        self._lock = threading.Lock()

    def _parser(self) -> Parser:
        p: Parser | None = getattr(self._local, "parser", None)
        if p is None:
            p = Parser(_LANG)
            self._local.parser = p
        return p

    def _tree(self, digest: bytes, data: bytes) -> Tree:
        """同じ中身のファイルは 1 回だけ構文解析する。木はスレッドごとに持つ（Issue #180・#218）。"""
        trees: OrderedDict[bytes, Tree] | None = getattr(self._local, "trees", None)
        if trees is None:
            trees = OrderedDict()
            self._local.trees = trees
        tree = trees.get(digest)
        if tree is None:
            tree = self._parser().parse(data)
            trees[digest] = tree
            while len(trees) > _TREES_MAX:
                trees.popitem(last=False)
        else:
            trees.move_to_end(digest)
        return tree

    def _excerpt(self, source: str) -> Node | None:
        # 抜粋は関数ごとに読む。途中で切れた構文や複数の定義からは推測しない。
        root = self._parser().parse(source.encode()).root_node
        nodes = [n for n in root.named_children if n.type != "comment"]
        if root.has_error or len(nodes) != 1:
            return None
        top = nodes[0]
        node = top.child_by_field_name("definition") if top.type == "decorated_definition" else top
        return node if node is not None and node.type == "function_definition" else None

    def constant_filenames(self, source: str) -> tuple[set[str], str]:
        if len(source) > constant_filenames.MAX_SOURCE:
            return set(), source
        node = self._excerpt(source)
        return constant_filenames.filenames(node, source) if node else (set(), source)

    def http_headers(self, source: str) -> tuple[set[str], str]:
        node = self._excerpt(source)
        return _http_headers(node, source) if node is not None else (set(), source)

    def binds_local(self, source: str, name: str) -> bool:
        node = self._excerpt(source)
        if node is None:
            return False
        col = _Collector(None)
        col.bindings(node.child_by_field_name("body"))
        var = col.vars.get(name)
        return (
            var is not None
            and var.kind in ("assign", "for", "with", "except", "walrus")
            and bool(var.assigned)
            and name not in col.outer
        )

    def inside(
        self, text: str, line_start: int, line_end: int, *, path: str = "", name: str = ""
    ) -> Scope | None:
        data = text.encode()
        digest = hashlib.blake2b(data, digest_size=16).digest()
        if path.endswith(".rs"):
            if getattr(self._local, "rust_key", None) != digest:
                self._local.rust = rust_scopes(data)
                self._local.rust_key = digest
            rust_defs: dict[tuple[int, int, str], Scope] = self._local.rust
            return rust_defs.get((line_start, line_end, name))
        if path.endswith(".go"):
            if getattr(self._local, "go_key", None) != digest:
                self._local.go = go_scopes(data)
                self._local.go_key = digest
            definitions: dict[tuple[int, int, str], Scope] = self._local.go
            return definitions.get((line_start, line_end, name))
        if path.endswith((".ts", ".tsx")):
            ts_key = (digest, path.endswith(".tsx"))
            if getattr(self._local, "ts_key", None) != ts_key:
                self._local.ts = ts_scopes(data, ts_key[1])
                self._local.ts_key = ts_key
            scopes: dict[tuple[int, int, str], Scope] = self._local.ts
            return scopes.get((line_start, line_end, name))
        key = (digest, line_start, line_end)
        with self._lock:
            if key in self._seen:
                self._seen.move_to_end(key)
                return self._seen[key]
        tree = self._tree(key[0], data)
        node = _find(tree.root_node, line_start, line_end)
        got: Scope | None = None
        if node is not None:
            got = _function(node) if node.type == "function_definition" else _class(node)
        with self._lock:
            self._seen[key] = got
            while len(self._seen) > _SEEN_MAX:
                self._seen.popitem(last=False)
        return got
