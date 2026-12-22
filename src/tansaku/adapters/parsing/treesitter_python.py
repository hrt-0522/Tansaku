"""tree-sitter（Python の文法）で読み、事実（facts）にするアダプター。対象のコードは動かさない。"""

from __future__ import annotations

from collections import Counter
from collections.abc import Container, Iterator
from pathlib import Path

import tree_sitter_python
from tree_sitter import Language, Node, Parser

from tansaku.languages.python.facts import (
    Ann,
    AssignFact,
    Attr,
    Call,
    CallFact,
    Concat,
    DefFact,
    DictLit,
    Elem,
    Expr,
    ImportFact,
    Lit,
    ModuleFacts,
    Name,
    Other,
    RefFact,
    Str,
    Subscript,
    TypeFact,
)
from tansaku.languages.python.layout import (
    PROJECT_MARKERS,
    SKIP_DIRS,
    project_prefix,
)

# 値の型が文法で決まるもの（`xs = []` の xs.append は組み込みの list）
_LITERALS = {
    "list_comprehension": "list",
    "set": "set",
    "set_comprehension": "set",
    "dictionary_comprehension": "dict",
    "concatenated_string": "str",
    "integer": "int",
    "float": "float",
    "true": "bool",
    "false": "bool",
}


_LANG = Language(tree_sitter_python.language())


def _text(node: Node | None) -> str:
    if node is None or node.text is None:
        return ""
    return node.text.decode("utf-8", errors="replace")


def module_name(rel: Path) -> tuple[str, bool]:
    parts = list(rel.with_suffix("").parts)
    if len(parts) > 1 and parts[0] == "src":
        parts = parts[1:]
    is_package = parts[-1] == "__init__"
    if is_package:
        parts = parts[:-1]
    return ".".join(parts) or "__root__", is_package


def _keyword_value(name: str, node: Node | None) -> Expr:
    """methods は型の和と混同せず、直接書かれた文字列の並びだけを残す。"""
    if node is None or name != "methods":
        return to_expr(node)
    t = node.type
    if t in ("list", "tuple", "set"):
        strings = []
        for child in node.named_children:
            if child.type == "comment":
                continue
            if child.type != "string" or not isinstance(item := to_expr(child), Str):
                return Lit(t)
            strings.append(item.value)
        return Lit(t, tuple(strings))
    return to_expr(node)


def to_expr(node: Node | None) -> Expr:
    if node is None:
        return Other("")
    t = node.type
    if t == "identifier":
        return Name(_text(node))
    if t == "attribute":
        return Attr(
            to_expr(node.child_by_field_name("object")),
            _text(node.child_by_field_name("attribute")),
        )
    if t == "call":
        args, kwargs = [], []
        arglist = node.child_by_field_name("arguments")
        if arglist is not None and arglist.type == "argument_list":
            for a in arglist.named_children:
                if a.type == "keyword_argument":
                    name = _text(a.child_by_field_name("name"))
                    kwargs.append((name, _keyword_value(name, a.child_by_field_name("value"))))
                elif a.type not in ("comment",):
                    args.append(to_expr(a))
        return Call(to_expr(node.child_by_field_name("function")), tuple(args), tuple(kwargs))
    if t == "subscript":
        return Subscript(
            to_expr(node.child_by_field_name("value")),
            tuple(to_expr(c) for c in node.children_by_field_name("subscript")),
        )
    if t == "type" and node.named_child_count == 1:
        return to_expr(node.named_children[0])
    if t == "union_type":
        # 型の `list[X] | None` は list[X] とみなす（None でない 1 つ目）
        kids = [k for k in node.named_children if _text(k) != "None"]
        return to_expr(kids[0]) if kids else Other(_text(node)[:80])
    if t == "generic_type":
        kids = node.named_children
        items = []
        for k in kids[1:]:
            if k.type == "type_parameter":
                items += [to_expr(c) for c in k.named_children]
        return Subscript(to_expr(kids[0]) if kids else Other(""), tuple(items))
    if t == "binary_operator" and _text(node.child_by_field_name("operator")) == "|":
        # 型の `X | None` は X とみなす
        left, right = node.child_by_field_name("left"), node.child_by_field_name("right")
        return to_expr(
            left
            if right is not None and right.type == "none"
            else right
            if left is not None and left.type == "none"
            else left
        )
    if t == "string":
        if any(c.type == "interpolation" for c in node.named_children):
            return Other(_text(node))
        return Str("".join(_text(c) for c in node.named_children if c.type == "string_content"))
    if t == "binary_operator" and _text(node.child_by_field_name("operator")) == "+":
        return Concat(
            to_expr(node.child_by_field_name("left")), to_expr(node.child_by_field_name("right"))
        )
    if t in ("list", "tuple"):
        return Lit(t, items=tuple(to_expr(c) for c in node.named_children if c.type != "comment"))
    if t in _LITERALS:
        return Lit(_LITERALS[t])
    if t == "dictionary":
        return DictLit(
            tuple(
                to_expr(p.child_by_field_name("value"))
                for p in node.named_children
                if p.type == "pair"
            )
        )
    if t == "parenthesized_expression" and node.named_child_count == 1:
        return to_expr(node.named_children[0])
    return Other(_text(node)[:80])


def _static_type(node: Node) -> bool:
    """型として書かれた名前・添字・和型だけを残す。式を評価しない。"""
    if node.type in ("identifier", "none", "ellipsis"):
        return True
    if node.type == "string":
        return not any(c.type == "interpolation" for c in node.named_children)
    if node.type == "binary_operator":
        if _text(node.child_by_field_name("operator")) != "|":
            return False
    elif node.type not in (
        "type",
        "attribute",
        "generic_type",
        "type_parameter",
        "subscript",
        "union_type",
        "parenthesized_expression",
    ):
        return False
    return all(_static_type(c) for c in node.named_children if c.type != "comment")


def _type_fact(node: Node) -> TypeFact | None:
    if node.has_error or not _static_type(node):
        return None
    inner = node
    while inner.type in ("type", "parenthesized_expression") and inner.named_child_count == 1:
        inner = inner.named_children[0]
    name = to_expr(inner) if inner.type in ("identifier", "attribute") else None
    return TypeFact(_text(node), node.start_point[0] + 1, name)


def _raised_name(node: Node) -> Expr | None:
    if node.has_error or not node.named_children:
        return None
    # to_expr は和型などを簡略化するため、先に元の構文を確かめる。
    target = node.named_children[0]
    while target.type == "parenthesized_expression" and target.named_child_count == 1:
        target = target.named_children[0]
    if target.type == "call":
        func = target.child_by_field_name("function")
        if func is None:
            return None
        target = func
    base = target
    while base.type == "attribute":
        obj = base.child_by_field_name("object")
        if obj is None:
            return None
        base = obj
    return to_expr(target) if base.type == "identifier" else None


def _is_main_guard(cond: Node | None) -> bool:
    if cond is None:
        return False
    s = _text(cond).replace("'", '"').replace(" ", "")
    return s in ('__name__=="__main__"', '"__main__"==__name__')


class _Visitor:
    def __init__(self, facts: ModuleFacts):
        self.f = facts
        # 相対 import の起点には、ファイルを区別するための前置きを含めない。
        name = facts.ambiguous_name or facts.module
        self.base_pkg = name if facts.is_package else name.rpartition(".")[0]
        self._quals: set[str] = set()

    # --- imports ---
    def _abs(self, level: int, mod: str) -> str:
        base = self.base_pkg.split(".") if self.base_pkg else []
        if level > 1:
            base = base[: len(base) - (level - 1)]
        return ".".join([*base, *([mod] if mod else [])])

    def import_stmt(self, node: Node, scope: str) -> None:
        for n in node.children_by_field_name("name"):
            if n.type == "aliased_import":
                dotted = _text(n.child_by_field_name("name"))
                alias = _text(n.child_by_field_name("alias"))
                self.f.imports.append(
                    ImportFact(alias, dotted, dotted, n.start_point[0] + 1, scope=scope)
                )
            else:
                dotted = _text(n)
                head = dotted.split(".")[0]
                self.f.imports.append(
                    ImportFact(head, head, dotted, n.start_point[0] + 1, scope=scope)
                )

    def import_from(self, node: Node, scope: str) -> None:
        mod_node = node.child_by_field_name("module_name")
        if mod_node is None:
            return
        level, mod = 0, ""
        if mod_node.type == "relative_import":
            for c in mod_node.children:
                if c.type == "import_prefix":
                    level = len(_text(c))
                elif c.type == "dotted_name":
                    mod = _text(c)
        else:
            mod = _text(mod_node)
        prefix = "." * level + mod
        base = self._abs(level, mod) if level else mod
        line = node.start_point[0] + 1
        if any(c.type == "wildcard_import" for c in node.children):
            self.f.imports.append(
                ImportFact(None, base, prefix + ".*", line, star=True, scope=scope)
            )
            return
        for n in node.children_by_field_name("name"):
            if n.type == "aliased_import":
                name = _text(n.child_by_field_name("name"))
                alias = _text(n.child_by_field_name("alias"))
            else:
                name = alias = _text(n)
            target = f"{base}.{name}" if base else name
            raw = f"{prefix}.{name}" if mod else f"{prefix}{name}"
            self.f.imports.append(ImportFact(alias, target, raw, line, scope=scope))

    # --- definitions ---
    def definition(self, node: Node, scope: str, decorators: list[Node]) -> None:
        name = _text(node.child_by_field_name("name"))
        qual = f"{scope}.{name}"
        kind = "class" if node.type == "class_definition" else "function"
        line = node.start_point[0] + 1
        redefines = None
        if qual in self._quals:
            # 同じ名前で定義し直した：2 つ目からは行で区別し、最初の定義から結ぶ（Issue #73）
            redefines, qual = qual, f"{qual}@L{line}"
        self._quals.add(qual)
        d = DefFact(qual, kind, name, scope, line, node.end_point[0] + 1, redefines=redefines)
        for dec in decorators:
            expr_node = dec.named_children[0] if dec.named_children else None
            d.decorators.append(to_expr(expr_node))
            if expr_node is not None:
                args = expr_node.child_by_field_name("arguments")
                for arg in args.named_children if args is not None else []:
                    if _text(arg.child_by_field_name("name")) == "response_model":
                        value = arg.child_by_field_name("value")
                        if value is not None and (model := _type_fact(value)):
                            d.response_models[len(d.decorators) - 1] = model
                # デコレーターの式は定義の外の段（scope）で評価される
                self.visit(expr_node, scope, skip_ref=True)
        if kind == "class":
            sup = node.child_by_field_name("superclasses")
            if sup is not None:
                for b in sup.named_children:
                    if b.type != "keyword_argument":
                        d.bases.append(to_expr(b))
                self.visit(sup, scope)
        else:
            params = node.child_by_field_name("parameters")
            for p in params.named_children if params is not None else []:
                pname = p.child_by_field_name("name") if p.type != "identifier" else p
                if pname is None and p.named_children:
                    pname = p.named_children[0]
                if pname is not None and pname.type == "identifier":
                    d.params.append(_text(pname))
                    ann = p.child_by_field_name("type")
                    if ann is not None:
                        d.param_types[_text(pname)] = to_expr(ann)
                for field in ("value", "type"):
                    sub = p.child_by_field_name(field)
                    if sub is not None:
                        self._collect_calls(sub, d.signature_calls)
                        if field == "value":
                            self.visit(sub, scope)
            ret = node.child_by_field_name("return_type")
            if ret is not None:
                d.returns = to_expr(ret)
                d.return_annotation = _type_fact(ret)
        self.f.defs.append(d)
        body = node.child_by_field_name("body")
        if body is not None:
            self.visit(body, qual)

    def _collect_calls(self, node: Node, out: list[Call]) -> None:
        if node.type == "call":
            e = to_expr(node)
            if isinstance(e, Call):
                out.append(e)
        for c in node.named_children:
            self._collect_calls(c, out)

    # --- walking ---
    def visit(self, node: Node, scope: str, skip_ref: bool = False) -> None:
        t = node.type
        line = node.start_point[0] + 1
        if t in ("function_definition", "class_definition"):
            self.definition(node, scope, [])
            return
        if t == "decorated_definition":
            decs = [c for c in node.named_children if c.type == "decorator"]
            inner = node.child_by_field_name("definition")
            if inner is not None:
                self.definition(inner, scope, decs)
            return
        if t == "raise_statement" and (name := _raised_name(node)):
            self.f.raises.append(RefFact(scope, name, line))
            # 通常の走査も続け、例外の生成や引数の呼び出しを従来どおり残す
        if t == "import_statement":
            self.import_stmt(node, scope)
            return
        if t == "import_from_statement":
            self.import_from(node, scope)
            return
        if t in ("type", "comment"):
            return
        if t == "string" and not any(c.type == "interpolation" for c in node.named_children):
            return
        if (
            t == "if_statement"
            and scope == self.f.module
            and _is_main_guard(node.child_by_field_name("condition"))
        ):
            self.f.has_main_guard = True
        if t == "call":
            func = node.child_by_field_name("function")
            expr = to_expr(node)
            assert isinstance(expr, Call)
            self.f.calls.append(CallFact(scope, expr, _text(func), line))
            if func is None:
                pass
            elif func.type == "attribute":
                self._visit_inner(func.child_by_field_name("object"), scope)
            elif func.type not in ("identifier",):
                self.visit(func, scope, skip_ref=True)
            args = node.child_by_field_name("arguments")
            if args is not None:
                self.visit(args, scope)
            return
        if t in ("assignment", "augmented_assignment"):
            left = node.child_by_field_name("left")
            right = node.child_by_field_name("right")
            ann = node.child_by_field_name("type")
            if t == "assignment" and left is not None and (right is not None or ann is not None):
                # 型注釈があれば、右辺より型注釈を信じる
                value = (
                    Ann(to_expr(ann), to_expr(right) if right else None)
                    if ann is not None
                    else to_expr(right)
                )
                if left.type == "identifier":
                    self.f.assigns.append(AssignFact(scope, _text(left), value, line))
                elif (
                    left.type == "attribute" and _text(left.child_by_field_name("object")) == "self"
                ):
                    target = "self." + _text(left.child_by_field_name("attribute"))
                    self.f.assigns.append(AssignFact(scope, target, value, line))
            if right is not None:
                self.visit(right, scope)
            return
        if t in ("for_statement", "for_in_clause"):
            left = node.child_by_field_name("left")
            right = node.child_by_field_name("right")
            if left is not None and right is not None and left.type == "identifier":
                self.f.assigns.append(
                    AssignFact(
                        scope, _text(left), Elem(to_expr(right), node.end_point[0] + 1), line
                    )
                )
        if t == "as_pattern":
            # `with Session(e) as s:` は s = Session(e) とみなす（__enter__ は追わない）
            value_node = node.named_children[0] if node.named_children else None
            alias = node.child_by_field_name("alias")
            ident = alias.named_children[0] if alias is not None and alias.named_children else None
            while ident is not None and ident.type == "parenthesized_expression":
                ident = ident.named_children[0] if ident.named_children else None
            if value_node is not None and ident is not None and ident.type == "identifier":
                self.f.assigns.append(AssignFact(scope, _text(ident), to_expr(value_node), line))
            if value_node is not None:
                self.visit(value_node, scope)
            return
        if t == "keyword_argument":
            v = node.child_by_field_name("value")
            if v is not None:
                self.visit(v, scope)
            return
        if t == "pair":
            v = node.child_by_field_name("value")
            if v is not None:
                self.visit(v, scope)
            return
        if t in ("identifier", "attribute"):
            if not skip_ref:
                self.f.refs.append(RefFact(scope, to_expr(node), line))
            if t == "attribute":
                self._visit_inner(node.child_by_field_name("object"), scope)
            return
        for c in node.named_children:
            self.visit(c, scope)

    def _visit_inner(self, obj: Node | None, scope: str) -> None:
        """`a.b.c` の土台の中の呼び出し（`f().x`）だけを拾う。名前そのものは参照にしない。"""
        while obj is not None and obj.type == "attribute":
            obj = obj.child_by_field_name("object")
        if obj is not None and obj.type not in ("identifier",):
            self.visit(obj, scope, skip_ref=True)


def _local_target(target: str, prefix: str, local: Container[str]) -> str:
    """同じプロジェクトにあるモジュールへの import を、前置きの付いた名前に直す。"""
    if target.startswith(prefix):
        return target
    parts = target.split(".")
    for i in range(len(parts), 0, -1):
        if ".".join(parts[:i]) in local:
            return prefix + target
    return target


class TreeSitterParser:
    def __init__(self) -> None:
        self._parser = Parser(_LANG)
        self.errors: list[str] = []

    @staticmethod
    def _skipped(rel: Path) -> bool:
        return any(part in SKIP_DIRS or part.startswith(".") for part in rel.parts[:-1])

    def source_roots(self, root: Path) -> list[Path]:
        """名前の根。pyproject.toml などのあるフォルダと、その src/。深いものから並べる。"""
        roots = {root}
        for marker in PROJECT_MARKERS:
            for m in root.rglob(marker):
                if self._skipped(m.relative_to(root)):
                    continue
                roots.add(m.parent)
                if (m.parent / "src").is_dir():
                    roots.add(m.parent / "src")
        return sorted(roots, key=lambda p: len(p.parts), reverse=True)

    def iter_files(self, root: Path) -> Iterator[tuple[Path, Path, Path]]:
        """(ファイル, いちばん近い名前の根からの相対パス, 見せるパス) を返す。"""
        for p, rel, shown, _ in self._files(root):
            yield p, rel, shown

    def _files(self, root: Path) -> Iterator[tuple[Path, Path, Path, Path]]:
        """iter_files に、ファイルの属するプロジェクトのフォルダを足したもの。"""
        roots = self.source_roots(root)
        for p in sorted(root.rglob("*.py")):
            if self._skipped(p.relative_to(root)):
                continue
            base = next(r for r in roots if p.is_relative_to(r))
            project = base.parent if base.name == "src" and base != root else base
            yield p, p.relative_to(base), p.relative_to(root), project

    def parse_file(
        self,
        path: Path,
        rel: Path,
        shown: Path | None = None,
        prefix: str = "",
        *,
        collision_path: Path | None = None,
    ) -> ModuleFacts:
        """rel は名前の根からの相対パス（モジュールの名前になる）。shown は見せるパス。

        prefix は、ほかのプロジェクトと名前がぶつかるときに付けるプロジェクトの場所（ADR 0025）。
        collision_path は、同じプロジェクト内で名前が重なるときだけ渡すプロジェクト相対パス。
        """
        shown = shown or rel
        src = path.read_bytes()
        tree = self._parser.parse(src)
        if tree.root_node.has_error:
            self.errors.append(shown.as_posix())
        mod, is_pkg = module_name(rel)
        facts = ModuleFacts(prefix + mod, shown.as_posix(), is_pkg, tree.root_node.end_point[0] + 1)
        if collision_path is not None:
            # // は通常のプロジェクトの前置きに現れない。点は修飾名の区切りなので逃がす。
            stem = collision_path.with_suffix("").as_posix().replace("%", "%25").replace(".", "%2E")
            facts.ambiguous_name = facts.module
            facts.module = f"{prefix}{stem}//{mod}"
        _Visitor(facts).visit(tree.root_node, facts.module)
        return facts

    def parse(self, root: Path) -> list[ModuleFacts]:
        files = list(self._files(root))
        # 同じモジュールの名前が別のプロジェクトにもあれば、そのプロジェクトの全部に前置きを付ける
        projects_of: dict[str, set[Path]] = {}
        local: dict[Path, Counter[str]] = {}
        for _, rel, _, project in files:
            name = module_name(rel)[0]
            projects_of.setdefault(name, set()).add(project)
            local.setdefault(project, Counter())[name] += 1
        colliding = {p for ps in projects_of.values() if len(ps) > 1 for p in ps}
        prefix = {p: project_prefix(root, p) for p in colliding}
        out: list[ModuleFacts] = []
        for p, rel, shown, project in files:
            names = local[project]
            ambiguous = names[module_name(rel)[0]] > 1
            collision_path = p.relative_to(project) if ambiguous else None
            f = self.parse_file(
                p, rel, shown, prefix.get(project, ""), collision_path=collision_path
            )
            if project in prefix:
                for imp in f.imports:
                    imp.target = _local_target(imp.target, prefix[project], names)
            out.append(f)
        return out
