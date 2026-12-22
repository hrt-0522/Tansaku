"""結びつけ役：読み取った事実から、決まった手順だけで点とつながりを作る。LLM は使わない。

名前の束ね方（import・def・代入・引数）をスコープごとに持ち、呼び出し先の式をたどる。
結べないものは捨てず、理由の付いた unresolved のつながりにする。
"""

from __future__ import annotations

import builtins
from dataclasses import dataclass, field

from tansaku.domain.map import ClassShape, Edge, EdgeKind, EdgeStatus, Node, NodeKind
from tansaku.domain.map import CodeMap as Graph

CONTAINS = EdgeKind.CONTAINS
IMPORTS = EdgeKind.IMPORTS
CALLS = EdgeKind.CALLS
REFERENCES = EdgeKind.REFERENCES
DECORATED_BY = EdgeKind.DECORATED_BY
DEPENDS = EdgeKind.DEPENDS
RESOLVED = EdgeStatus.RESOLVED
CANDIDATE = EdgeStatus.CANDIDATE
UNRESOLVED = EdgeStatus.UNRESOLVED
EXTERNAL = EdgeStatus.EXTERNAL
from tansaku.languages.python.facts import (
    Ann,
    AssignFact,
    Attr,
    Call,
    Concat,
    DefFact,
    DictLit,
    Elem,
    Expr,
    ImportFact,
    Lit,
    ModuleFacts,
    Name,
    Str,
    Subscript,
    TypeFact,
)

_BUILTINS = set(dir(builtins))
_BUILTIN_EXCEPTIONS = {
    f"builtins.{name}"
    for name, obj in vars(builtins).items()
    if isinstance(obj, type) and issubclass(obj, BaseException)
}
_MAX_DEPTH = 25
# 要素の型を 1 つ目の引数に持つ入れ物
_CONTAINERS = frozenset(
    {
        "list",
        "List",
        "set",
        "Set",
        "frozenset",
        "FrozenSet",
        "tuple",
        "Tuple",
        "Sequence",
        "MutableSequence",
        "Iterable",
        "Iterator",
        "Collection",
        "Generator",
        "AsyncIterator",
        "AsyncIterable",
        "AsyncGenerator",
        "dict",
        "Dict",
        "Mapping",
        "MutableMapping",
    }
)
# 中の型をそのまま表す包み（Annotated[X, ...] は X）
_WRAPPERS = frozenset({"Annotated", "Optional", "ClassVar", "Final", "Required", "NotRequired"})


@dataclass(frozen=True)
class R:
    """式を結んだ結果。"""

    kind: str  # node / instance / super / external / ext_instance / dict / candidates / unresolved
    id: str | None = None
    ids: tuple[str, ...] = ()
    reason: str | None = None
    values: tuple[Expr, ...] = ()
    scope: str | None = None


def _unres(reason: str) -> R:
    return R("unresolved", reason=reason)


def expr_text(e: Expr) -> str:
    match e:
        case Name(id=i):
            return i
        case Attr(base=b, attr=a):
            return f"{expr_text(b)}.{a}"
        case Call(func=f):
            return f"{expr_text(f)}(...)"
        case Subscript(base=b):
            return f"{expr_text(b)}[...]"
        case Str(value=v):
            return repr(v)
        case _:
            return "<expr>"


@dataclass
class _Binding:
    kind: str  # def / import / assign / param
    line: int
    target: DefFact | ImportFact | AssignFact | None = None
    owner: str = ""  # param の持ち主の関数
    index: int = 0

    def assign(self) -> AssignFact:
        assert isinstance(self.target, AssignFact), self
        return self.target

    def imp(self) -> ImportFact:
        assert isinstance(self.target, ImportFact), self
        return self.target

    def defn(self) -> DefFact:
        assert isinstance(self.target, DefFact), self
        return self.target


@dataclass
class Resolver:
    modules: dict[str, ModuleFacts] = field(default_factory=dict)
    defs: dict[str, DefFact] = field(default_factory=dict)
    scopes: dict[str, dict[str, list[_Binding]]] = field(default_factory=dict)
    stars: dict[str, list[str]] = field(default_factory=dict)
    class_attrs: dict[str, dict[str, AssignFact]] = field(default_factory=dict)
    ambiguous_modules: set[str] = field(default_factory=set)
    roots: set[str] = field(default_factory=set)
    # フレームワークのアダプターが教える引数の型（pytest の fixture など）。(関数, 引数) → R
    param_hints: dict[tuple[str, str], R] = field(default_factory=dict)
    # 外の関数の戻り値を例外クラスと誤認しないよう、分かるクラス名だけを使う。
    exception_classes: set[str] = field(default_factory=_BUILTIN_EXCEPTIONS.copy)
    _subs: dict[str, set[str]] | None = None
    _impls: dict[str, list[str]] = field(default_factory=dict)

    @classmethod
    def build(cls, facts: list[ModuleFacts]) -> Resolver:
        r = cls()
        for m in facts:
            if m.ambiguous_name:
                r.ambiguous_modules.add(m.ambiguous_name)
            r.modules[m.module] = m
            r.roots.add(m.module.split(".")[0])
            r.scopes.setdefault(m.module, {})
            for d in m.defs:
                r.defs[d.qualname] = d
        for m in facts:
            for d in m.defs:
                r._bind(d.parent, d.name, _Binding("def", d.line_start, d))
                for i, p in enumerate(d.params):
                    r._bind(d.qualname, p, _Binding("param", d.line_start, None, d.qualname, i))
            for imp in m.imports:
                if imp.star:
                    r.stars.setdefault(m.module, []).append(imp.target)
                else:
                    r._bind(imp.scope or m.module, imp.alias, _Binding("import", imp.line, imp))
            for a in m.assigns:
                if a.target.startswith("self."):
                    owner = r.defs.get(a.scope)
                    if owner is not None and owner.parent in r.defs:
                        attrs = r.class_attrs.setdefault(owner.parent, {})
                        if a.target[5:] not in attrs or isinstance(a.value, Ann):
                            attrs[a.target[5:]] = a
                else:
                    r._bind(a.scope, a.target, _Binding("assign", a.line, a))
        return r

    def _bind(self, scope: str, name: str | None, b: _Binding) -> None:
        if name:
            self.scopes.setdefault(scope, {}).setdefault(name, []).append(b)

    # --- scopes ---
    def is_class(self, q: str | None) -> bool:
        if q is None:
            return False
        d = self.defs.get(q)
        return d is not None and d.kind == "class"

    def module_of(self, scope: str) -> str:
        while scope in self.defs:
            scope = self.defs[scope].parent
        return scope

    def chain(self, scope: str) -> list[str]:
        out = [scope]
        p = self.defs[scope].parent if scope in self.defs else None
        while p is not None:
            if not self.is_class(p):
                out.append(p)
            p = self.defs[p].parent if p in self.defs else None
        return out

    def _binding(self, scope: str | None, name: str) -> _Binding | None:
        if scope is None:
            return None
        bs = self.scopes.get(scope, {}).get(name)
        if not bs:
            return None
        for b in bs:
            # 型を書いた引数は、書き直しても型を保つとみなす（mypy と同じ）
            if b.kind == "param" and name in self.defs[b.owner].param_types:
                return b
        return max(bs, key=lambda b: b.line)

    def binding_value(self, scope: str, name: str) -> Expr | None:
        b = self._binding(scope, name)
        if b is not None and b.kind == "assign":
            return b.assign().value
        return None

    # --- resolving ---
    def resolve_expr(self, e: Expr, scope: str, depth: int = 0) -> R:
        if depth > _MAX_DEPTH:
            return _unres("depth")
        match e:
            case Name(id=n):
                return self.resolve_name(n, scope, depth + 1)
            case Attr(base=b, attr=a):
                return self.member(self.resolve_expr(b, scope, depth + 1), a, depth + 1)
            case Call():
                return self.call_result(e, scope, depth + 1)
            case Subscript(base=b):
                rb = self.resolve_expr(b, scope, depth + 1)
                if rb.kind == "dict":
                    return self.dict_candidates(rb, depth + 1)
                if rb.kind in ("external", "ext_instance"):
                    return R("ext_instance", id=f"{rb.id}[]")
                return _unres("subscript")
            case DictLit(values=v):
                return R("dict", values=v, scope=scope)
            case Lit(type_name=t):
                return R("ext_instance", id=f"builtins.{t}")
            case Ann(ann=a):
                return self.type_of(a, self._ann_scope(scope), depth + 1)
            case Elem(base=b):
                return self.element_of(b, scope, depth + 1)
            case Str() | Concat():
                return R("ext_instance", id="builtins.str")
            case _:
                return _unres("expression")

    def resolve_name(self, n: str, scope: str, depth: int = 0) -> R:
        for s in self.chain(scope):
            b = self._binding(s, n)
            if b is not None:
                return self.resolve_binding(b, s, depth + 1)
        mod = self.module_of(scope)
        for star in self.stars.get(mod, []):
            if self._is_ambiguous(star):
                return _unres("ambiguous_module")
            if star in self.modules:
                r = self.module_binding(star, n, depth + 1)
                if r.kind != "unresolved":
                    return r
            else:
                return R("external", id=f"{star}.{n}")
        if n in _BUILTINS:
            return R("external", id=f"builtins.{n}")
        return _unres("unknown_name")

    def resolve_binding(self, b: _Binding, scope: str, depth: int) -> R:
        if b.kind == "def":
            return R("node", id=b.defn().qualname)
        if b.kind == "import":
            return self.resolve_target(b.imp().target, depth + 1)
        if b.kind == "assign":
            return self.resolve_expr(b.target.value, scope, depth + 1)  # type: ignore[union-attr]
        if b.kind == "param":
            fn = self.defs[b.owner]
            if b.index == 0 and self.is_class(fn.parent):
                decs = {expr_text(d) for d in fn.decorators}
                if "staticmethod" in decs:
                    return _unres("parameter")
                if "classmethod" in decs:
                    return R("node", id=fn.parent)
                return R("instance", id=fn.parent)
            hint = self.param_hints.get((fn.qualname, self._param_name(fn, b.index)))
            if hint is not None:
                return hint
            ann = fn.param_types.get(self._param_name(fn, b.index))
            if ann is not None:
                t = self.type_of(ann, fn.parent, depth + 1)
                if t.kind != "unresolved":
                    return t
            return _unres("parameter")
        return _unres("unknown_name")

    def alias_value(self, name: str, scope: str, depth: int = 0) -> tuple[Expr, str] | None:
        """名前が代入で作られた値なら（import をたどって）その式とスコープを返す。"""
        if depth > _MAX_DEPTH:
            return None
        for s in self.chain(scope):
            b = self._binding(s, name)
            if b is None:
                continue
            if b.kind == "assign":
                return b.assign().value, s
            if b.kind == "import":
                mod, _, var = b.imp().target.rpartition(".")
                if mod in self.modules:
                    return self.alias_value(var, mod, depth + 1)
            return None
        return None

    @staticmethod
    def _param_name(fn: DefFact, index: int) -> str:
        return fn.params[index]

    def type_of(self, ann: Expr, scope: str, depth: int = 0) -> R:
        """型注釈の式を、その型の値（instance / ext_instance）にする。"""
        if depth > _MAX_DEPTH:
            return _unres("depth")
        match ann:
            case Str(value=v):  # 前方参照 "User"
                return (
                    self.type_of(Name(v), scope, depth + 1)
                    if v.isidentifier()
                    else _unres("annotation")
                )
            case Subscript(base=b, items=items):
                rb = self.resolve_expr(b, scope, depth + 1)
                last = expr_text(b).rsplit(".", 1)[-1]
                if last in _WRAPPERS and items:
                    return self.type_of(items[0], scope, depth + 1)
                if rb.kind in ("external", "ext_instance"):
                    return R("ext_instance", id=rb.id)
                if rb.kind == "node" and self.is_class(rb.id):
                    return R("instance", id=rb.id)
                return _unres("annotation")
            case Name(id=n):
                alias = self.alias_value(n, scope)
                if alias is not None:  # 型の別名 `RepoDep = Annotated[Repo, ...]`
                    return self.type_of(alias[0], alias[1], depth + 1)
        r = self.resolve_expr(ann, scope, depth + 1)
        if r.kind == "node" and self.is_class(r.id):
            return R("instance", id=r.id)
        if r.kind in ("external", "ext_instance"):
            return R("ext_instance", id=r.id)
        return _unres("annotation")

    def _ann_scope(self, scope: str) -> str:
        """型注釈の名前は、関数の中ならその関数のスコープ、クラスの本体ならクラスの外で引く。"""
        return self.defs[scope].parent if self.is_class(scope) else scope

    def annotation_of(self, e: Expr, scope: str, depth: int = 0) -> tuple[Expr, str] | None:
        """式の値の型注釈（どこかに書かれていれば）を、そのスコープと一緒に返す。"""
        if depth > _MAX_DEPTH:
            return None
        if isinstance(e, Name):
            for s in self.chain(scope):
                b = self._binding(s, e.id)
                if b is None:
                    continue
                if b.kind == "param":
                    fn = self.defs[b.owner]
                    ann = fn.param_types.get(self._param_name(fn, b.index))
                    return (ann, fn.parent) if ann is not None else None
                if b.kind == "assign":
                    v = b.assign().value
                    if isinstance(v, Ann):
                        return v.ann, self._ann_scope(s)
                    return self.annotation_of(v, s, depth + 1)
                return None
            return None
        if isinstance(e, Call):
            rf = self.resolve_expr(e.func, scope, depth + 1)
            fn_def = self.defs.get(rf.id) if rf.kind == "node" and rf.id is not None else None
            if fn_def is not None and fn_def.returns is not None:
                return fn_def.returns, fn_def.parent
            return None
        if isinstance(e, Attr):
            rb = self.resolve_expr(e.base, scope, depth + 1)
            if rb.kind in ("node", "instance") and rb.id is not None and self.is_class(rb.id):
                b = self._binding(rb.id, e.attr)
                if b is not None and b.kind == "assign" and isinstance(b.assign().value, Ann):
                    ann = b.assign().value
                    assert isinstance(ann, Ann)
                    return ann.ann, self.defs[rb.id].parent
                a = self._class_attr(rb.id, e.attr, depth + 1)
                if a is not None and isinstance(a.value, Ann):
                    return a.value.ann, a.scope
        return None

    def element_of(self, e: Expr, scope: str, depth: int = 0) -> R:
        """`for x in e` の x の型。型注釈の `list[X]` などから決める。"""
        found = self.annotation_of(e, scope, depth + 1)
        if found is not None:
            ann, s = found
            for _ in range(5):  # 別名と包みをほどく
                if isinstance(ann, Name):
                    alias = self.alias_value(ann.id, s)
                    if alias is None:
                        break
                    ann, s = alias
                elif (
                    isinstance(ann, Subscript)
                    and expr_text(ann.base).rsplit(".", 1)[-1] in _WRAPPERS
                    and ann.items
                ):
                    ann = ann.items[0]
                else:
                    break
            if (
                isinstance(ann, Subscript)
                and ann.items
                and expr_text(ann.base).rsplit(".", 1)[-1] in _CONTAINERS
            ):
                return self.type_of(ann.items[0], s, depth + 1)
        # 型注釈が無ければ、要素の型は分からない。外の入れ物を回しても、中身が中のものかもしれない
        return _unres("loop_variable")

    def _is_ambiguous(self, target: str) -> bool:
        if not self.ambiguous_modules:
            return False
        while target:
            if target in self.ambiguous_modules:
                return True
            target = target.rpartition(".")[0]
        return False

    def resolve_target(self, dotted: str, depth: int = 0) -> R:
        if depth > _MAX_DEPTH:
            return _unres("depth")
        if self._is_ambiguous(dotted):
            return _unres("ambiguous_module")
        if dotted in self.modules or dotted in self.defs:
            return R("node", id=dotted)
        parts = dotted.split(".")
        if parts[0] not in self.roots:
            return R("external", id=dotted)
        for i in range(len(parts) - 1, 0, -1):
            prefix = ".".join(parts[:i])
            if prefix in self.modules:
                r = self.module_binding(prefix, parts[i], depth + 1)
                for a in parts[i + 1 :]:
                    r = self.member(r, a, depth + 1)
                return r
        return _unres("missing_module")

    def module_binding(self, module: str, name: str, depth: int = 0) -> R:
        sub = f"{module}.{name}"
        if sub in self.ambiguous_modules:
            return _unres("ambiguous_module")
        b = self._binding(module, name)
        if b is not None:
            return self.resolve_binding(b, module, depth + 1)
        if sub in self.modules:
            return R("node", id=sub)
        for star in self.stars.get(module, []):
            if star in self.modules and star != module:
                r = self.module_binding(star, name, depth + 1)
                if r.kind != "unresolved":
                    return r
        return _unres("missing_symbol")

    def member(self, r: R, attr: str, depth: int = 0) -> R:
        if depth > _MAX_DEPTH:
            return _unres("depth")
        if r.reason == "ambiguous_module":
            return r
        if r.kind == "node" and r.id in self.modules:
            return self.module_binding(r.id, attr, depth + 1)
        if r.kind == "super":  # super().x は、継いだクラスから探す
            ext = None
            for rb in self._bases(r.id, depth):
                if rb.kind == "node" and self.is_class(rb.id):
                    m = self.class_member(rb.id, attr, depth + 1)
                    if m is not None and m.kind == "node":
                        return R("node", id=m.id, reason="super")  # 上書きの候補を出さない
                    ext = ext or m
                elif rb.kind in ("external", "ext_instance"):
                    ext = ext or R("external", id=f"{rb.id}.{attr}", reason="inherited")
            return ext or _unres("attribute")
        if r.kind in ("node", "instance") and self.is_class(r.id):
            m = self.class_member(r.id, attr, depth + 1)
            if m is not None and m.kind == "node":
                return m
            if r.kind == "instance":
                # 外のクラスを継いでいても、self.<属性> = ... の代入を先に見る
                a = self._class_attr(r.id, attr, depth + 1)
                if a is not None:
                    v = self.resolve_expr(a.value, a.scope, depth + 1)
                    return v if v.kind != "unresolved" else _unres("attribute")
            return m if m is not None else _unres("attribute")
        if r.kind in ("external", "ext_instance"):
            return R(r.kind, id=f"{r.id}.{attr}")
        if r.kind == "dict":
            return R("external", id=f"builtins.dict.{attr}")
        return _unres("attribute")

    def _bases(self, cls: str | None, depth: int) -> list[R]:
        if cls is None or cls not in self.defs:
            return []
        d = self.defs[cls]
        return [self.resolve_expr(b, d.parent, depth + 1) for b in d.bases]

    def class_member(
        self, cls: str | None, attr: str, depth: int = 0, seen: set[str] | None = None
    ) -> R | None:
        seen = seen or set()
        if cls is None or cls in seen or depth > _MAX_DEPTH:
            return None
        seen.add(cls)
        q = f"{cls}.{attr}"
        if q in self.defs:
            return R("node", id=q)
        b = self._binding(cls, attr)
        if b is not None:
            return self.resolve_binding(b, cls, depth + 1)
        ext = None
        for rb in self._bases(cls, depth):
            if rb.kind == "node" and self.is_class(rb.id):
                m = self.class_member(rb.id, attr, depth + 1, seen)
                if m is not None:
                    return m
            elif rb.kind in ("external", "ext_instance"):
                ext = R("external", id=f"{rb.id}.{attr}", reason="inherited")
        return ext

    def _class_attr(
        self, cls: str | None, attr: str, depth: int, seen: set[str] | None = None
    ) -> AssignFact | None:
        seen = seen or set()
        if cls is None or cls in seen:
            return None
        seen.add(cls)
        a = self.class_attrs.get(cls, {}).get(attr)
        if a is not None:
            return a
        for rb in self._bases(cls, depth):
            if rb.kind == "node" and self.is_class(rb.id):
                a = self._class_attr(rb.id, attr, depth + 1, seen)
                if a is not None:
                    return a
        return None

    def call_result(self, c: Call, scope: str, depth: int) -> R:
        if isinstance(c.func, Name) and c.func.id == "getattr":
            rf = self.resolve_name("getattr", scope, depth + 1)
            if rf.kind == "external" and rf.id == "builtins.getattr":
                return self.getattr_candidates(c, scope, depth + 1)
        rf = self.resolve_expr(c.func, scope, depth + 1)
        if rf.kind == "external" and rf.id == "builtins.super":
            cls = self._enclosing_class(scope)
            if cls is not None:
                return R("super", id=cls)
        if rf.kind == "node" and self.is_class(rf.id):
            return R("instance", id=rf.id)
        if rf.kind in ("external", "ext_instance"):
            return R("ext_instance", id=rf.id)
        if rf.kind == "node" and rf.id in self.defs:
            fn = self.defs[rf.id]
            if fn.returns is not None:
                t = self.type_of(fn.returns, fn.parent, depth + 1)
                if t.kind != "unresolved":
                    return t
        return _unres("return_value")

    def _enclosing_class(self, scope: str) -> str | None:
        while scope in self.defs:
            parent = self.defs[scope].parent
            if self.is_class(parent):
                return parent
            scope = parent
        return None

    def _members(self, owner: R) -> list[str]:
        if owner.kind == "node" and owner.id in self.modules:
            return [q for q, d in self.defs.items() if d.parent == owner.id]
        if owner.kind in ("node", "instance") and self.is_class(owner.id):
            out, todo, seen = [], [owner.id], set()
            while todo:
                c = todo.pop()
                if c in seen:
                    continue
                seen.add(c)
                out += [q for q, d in self.defs.items() if d.parent == c]
                todo += [
                    b.id for b in self._bases(c, 0) if b.kind == "node" and self.is_class(b.id)
                ]
            return out
        return []

    def getattr_candidates(self, c: Call, scope: str, depth: int) -> R:
        if len(c.args) < 2:
            return _unres("getattr")
        owner = self.resolve_expr(c.args[0], scope, depth + 1)
        name = c.args[1]
        members = self._members(owner)
        if isinstance(name, Str):
            hit = [q for q in members if q.rsplit(".", 1)[1] == name.value]
            return R("node", id=hit[0]) if hit else self.member(owner, name.value, depth + 1)
        if isinstance(name, Concat) and isinstance(name.left, Str) and name.left.value:
            prefix = name.left.value
            hit = sorted({q for q in members if q.rsplit(".", 1)[1].startswith(prefix)})
            if hit:
                return R("candidates", ids=tuple(hit), reason="getattr")
        if owner.kind in ("external", "ext_instance"):
            return R("ext_instance", id=f"{owner.id}.<getattr>")
        return _unres("getattr")

    def dict_candidates(self, rd: R, depth: int) -> R:
        ids = []
        for v in rd.values:
            if rd.scope is None:
                break
            rv = self.resolve_expr(v, rd.scope, depth + 1)
            if rv.kind == "node" and rv.id in self.defs:
                ids.append(rv.id)
        if ids:
            return R("candidates", ids=tuple(sorted(set(ids))), reason="dict_dispatch")
        return _unres("dict_dispatch")

    # --- edges ---
    def callee_edges(
        self, src: str, call: Call, text: str, line: int, kind: EdgeKind = CALLS
    ) -> list[Edge]:
        func = call.func
        if isinstance(func, Subscript):
            rb = self.resolve_expr(func.base, src)
            if rb.kind == "dict":
                r = self.dict_candidates(rb, 0)
            elif rb.kind in ("external", "ext_instance"):
                r = R("external", id=f"{rb.id}[]")
            else:
                r = _unres("dict_dispatch")
        else:
            r = self.resolve_expr(func, src)
            if (
                isinstance(func, Call)
                and r.kind == "unresolved"
                and not (isinstance(func.func, Name) and func.func.id == "getattr")
            ):
                r = _unres("call_result")
        return self.edges_for(src, r, kind, text, line)

    def edges_for(self, src: str, r: R, kind: EdgeKind, text: str, line: int) -> list[Edge]:
        if r.kind == "node":
            dst = r.id
            if self.is_class(dst) and kind in (CALLS,):
                init = self.class_member(dst, "__init__")
                if init is not None and init.kind == "node":
                    dst = init.id
            if dst in self.modules and kind == CALLS:
                return [Edge(src, None, kind, UNRESOLVED, "module_call", text, line)]
            out = [Edge(src, dst, kind, RESOLVED, None, text, line)]
            if kind == CALLS and r.reason != "super":
                out += [
                    Edge(src, c, kind, CANDIDATE, why, text, line)
                    for c, why in self.dispatch_candidates(dst)
                ]
            return out
        if r.kind == "instance":
            m = self.class_member(r.id, "__call__")
            if m is not None and m.kind == "node":
                return [Edge(src, m.id, kind, RESOLVED, None, text, line)]
            return [Edge(src, None, kind, UNRESOLVED, "instance_call", text, line)]
        if r.kind in ("external", "ext_instance"):
            return [Edge(src, None, kind, EXTERNAL, r.reason, text, line, target=r.id)]
        if r.kind == "candidates":
            return [Edge(src, i, kind, CANDIDATE, r.reason, text, line) for i in r.ids]
        if r.kind == "dict":
            return [Edge(src, None, kind, UNRESOLVED, "dict_call", text, line)]
        return [Edge(src, None, kind, UNRESOLVED, r.reason, text, line)]

    # --- 上書きと Protocol ---
    def _subclass_map(self) -> dict[str, set[str]]:
        if self._subs is None:
            self._subs = {}
            for q, d in self.defs.items():
                if d.kind != "class":
                    continue
                for rb in self._bases(q, 0):
                    if rb.id is not None and (
                        (rb.kind == "node" and self.is_class(rb.id))
                        or (rb.kind == "external" and rb.id in self.exception_classes)
                    ):
                        self._subs.setdefault(rb.id, set()).add(q)
        return self._subs

    def is_protocol(self, cls: str) -> bool:
        return any(
            rb.kind in ("external", "ext_instance")
            and rb.id in ("typing.Protocol", "typing_extensions.Protocol")
            for rb in self._bases(cls, 0)
        )

    def _method_names(self, cls: str) -> set[str]:
        return {d.name for d in self.defs.values() if d.parent == cls and d.kind == "function"}

    def _protocol_impls(self, proto: str) -> list[str]:
        if proto not in self._impls:
            need = {n for n in self._method_names(proto) if not n.startswith("__")}
            impls = []
            if need:
                for q, d in self.defs.items():
                    if d.kind != "class" or q == proto or self.is_protocol(q):
                        continue
                    have = {m.rsplit(".", 1)[1] for m in self._members(R("node", id=q))}
                    if need <= have:
                        impls.append(q)
            self._impls[proto] = impls
        return self._impls[proto]

    def dispatch_candidates(self, method: str | None) -> list[tuple[str, str]]:
        """基底クラスや Protocol のメソッドへの呼び出しが、実際に行き着くかもしれない先。"""
        d = self.defs.get(method) if method is not None else None
        if d is None or method is None or d.kind != "function" or not self.is_class(d.parent):
            return []
        if d.name in ("__init__", "__new__"):
            return []
        out: list[tuple[str, str]] = []
        todo, seen = list(self._subclass_map().get(d.parent, ())), set()
        while todo:
            c = todo.pop()
            if c in seen:
                continue
            seen.add(c)
            q = f"{c}.{d.name}"
            if q in self.defs:
                out.append((q, "override"))
            todo += self._subclass_map().get(c, ())
        if self.is_protocol(d.parent):
            for impl in self._protocol_impls(d.parent):
                m = self.class_member(impl, d.name)
                if m is not None and m.kind == "node" and m.id is not None and m.id != method:
                    out.append((m.id, "protocol"))
        return sorted(set(out))

    def type_edge(self, d: DefFact, fact: TypeFact, kind: EdgeKind) -> Edge:
        if fact.name is not None:
            r = self.resolve_expr(fact.name, d.parent)
            if r.kind == "external" or (r.kind == "node" and self.is_class(r.id)):
                return self.edges_for(d.qualname, r, kind, fact.text, fact.line)[0]
        return Edge(d.qualname, None, kind, UNRESOLVED, "annotation", fact.text, fact.line)

    def _descendants(self, roots: set[str]) -> set[str]:
        subclasses = self._subclass_map()
        found = set(roots)
        todo = list(roots)
        while todo:
            for child in subclasses.get(todo.pop(), ()):
                if child not in found:
                    found.add(child)
                    todo.append(child)
        return found

    def _class_shapes(self) -> dict[str, ClassShape]:
        declared = {
            a.scope
            for m in self.modules.values()
            for a in m.assigns
            if self.is_class(a.scope) and isinstance(a.value, Ann)
        }
        # 依存先を一つ保持するだけのクラスまでデータ型とみなさない。
        instance = {
            cid
            for cid, attrs in self.class_attrs.items()
            if len(attrs) >= 2 or any(isinstance(a.value, Ann) for a in attrs.values())
        }
        # 同じクラスに複数の根拠がある場合は、後のものを優先する。
        shapes = {}
        for roots, shape in (
            (instance, ClassShape.INSTANCE_FIELDS),
            (declared, ClassShape.DECLARED_FIELDS),
            (self.exception_classes, ClassShape.EXCEPTION),
        ):
            for cid in self._descendants(roots):
                if self.is_class(cid):
                    shapes[cid] = shape
        return shapes

    def build_graph(self) -> Graph:
        g = Graph()
        shapes = self._class_shapes()
        for m in self.modules.values():
            g.nodes.append(
                Node(m.module, NodeKind.MODULE, m.module.rsplit(".", 1)[-1], m.path, 1, m.line_end)
            )
            for d in m.defs:
                g.nodes.append(
                    Node(
                        d.qualname,
                        NodeKind(d.kind),
                        d.name,
                        m.path,
                        d.line_start,
                        d.line_end,
                        d.parent,
                        class_shape=shapes.get(d.qualname, ClassShape.UNKNOWN),
                    )
                )
                g.edges.append(
                    Edge(d.parent, d.qualname, CONTAINS, RESOLVED, None, None, d.line_start)
                )
                if d.return_annotation is not None:
                    g.edges.append(self.type_edge(d, d.return_annotation, EdgeKind.RETURNS))
                if d.redefines is not None:
                    # 名前はどの定義も指しうる（分岐の中の定義など）。最初の定義から結んで落とさない
                    g.edges.append(
                        Edge(
                            d.redefines,
                            d.qualname,
                            DEPENDS,
                            RESOLVED,
                            "redefinition",
                            d.name,
                            d.line_start,
                        )
                    )
                if (
                    d.kind == "function"
                    and self.is_class(d.parent)
                    and d.name.startswith("__")
                    and d.name.endswith("__")
                ):
                    # __eq__ や __call__ は Python が、__init__ はクラスを値として渡された先が呼ぶ
                    g.edges.append(
                        Edge(
                            d.parent, d.qualname, DEPENDS, RESOLVED, "dunder", d.name, d.line_start
                        )
                    )
                for dec in d.decorators:
                    target = dec.func if isinstance(dec, Call) else dec
                    r = self.resolve_expr(target, d.parent)
                    g.edges += self.edges_for(
                        d.qualname, r, DECORATED_BY, expr_text(target), d.line_start
                    )
            for imp in m.imports:
                g.edges.append(self._import_edge(m.module, imp))
            for c in m.calls:
                g.edges += self.callee_edges(c.scope, c.call, c.text, c.line)
            for raised in m.raises:
                r = self.resolve_expr(raised.expr, raised.scope)
                if (r.kind == "node" and self.is_class(r.id)) or (
                    r.kind == "external" and r.id in self.exception_classes
                ):
                    g.edges += self.edges_for(
                        raised.scope, r, EdgeKind.RAISES, expr_text(raised.expr), raised.line
                    )
            for ref in m.refs:
                r = self.resolve_expr(ref.expr, ref.scope)
                if r.kind == "node" and r.id in self.defs:  # 関数もクラスも、値として渡せる
                    g.edges.append(
                        Edge(
                            ref.scope,
                            r.id,
                            REFERENCES,
                            RESOLVED,
                            None,
                            expr_text(ref.expr),
                            ref.line,
                        )
                    )
        return g

    def _import_edge(self, module: str, imp: ImportFact) -> Edge:
        t = imp.target
        if self._is_ambiguous(t):
            return Edge(module, None, IMPORTS, UNRESOLVED, "ambiguous_module", imp.raw, imp.line)
        if t in self.modules or t in self.defs:
            return Edge(module, t, IMPORTS, RESOLVED, None, imp.raw, imp.line)
        parts = t.split(".")
        if parts[0] not in self.roots:
            return Edge(module, None, IMPORTS, EXTERNAL, None, imp.raw, imp.line, target=t)
        r = self.resolve_target(t)
        if r.kind == "node":
            return Edge(module, r.id, IMPORTS, RESOLVED, None, imp.raw, imp.line)
        for i in range(len(parts) - 1, 0, -1):
            prefix = ".".join(parts[:i])
            if prefix in self.modules:
                if self._binding(prefix, parts[i]) is not None:
                    return Edge(module, prefix, IMPORTS, RESOLVED, "symbol", imp.raw, imp.line)
                # 結べない名前は結び先を持たない（地図の決まり）
                return Edge(module, None, IMPORTS, UNRESOLVED, "missing_symbol", imp.raw, imp.line)
        return Edge(module, None, IMPORTS, UNRESOLVED, "missing_module", imp.raw, imp.line)


__all__ = ["R", "Resolver", "expr_text"]
