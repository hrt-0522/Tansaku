"""フレームワークのアダプター：入口を見つけ、フレームワークが呼ぶつながりを足す。"""

from __future__ import annotations

import tomllib
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

from tansaku.domain.map import Edge, EdgeKind, EdgeStatus, EntryPoint
from tansaku.languages.python.facts import (
    Ann,
    Attr,
    Call,
    CallFact,
    Concat,
    DefFact,
    Elem,
    Expr,
    Lit,
    ModuleFacts,
    Name,
    Other,
    Str,
    Subscript,
)
from tansaku.languages.python.layout import SKIP_DIRS, project_prefix, split_prefix
from tansaku.languages.python.resolver import R, Resolver, expr_text

_ROUTE_METHODS = {
    "get",
    "post",
    "put",
    "delete",
    "patch",
    "options",
    "head",
    "trace",
    "api_route",
    "websocket",
}
_APP_TYPES = ("FastAPI", "APIRouter")
_DEPENDS_FUNCS = ("Depends", "Security")


Detected = tuple[list[EntryPoint], list[Edge]]


class _Adapter:
    """prepare を持たないアダプターの既定（何もしない）。"""

    name = ""

    def prepare(self, facts: list[ModuleFacts], r: Resolver) -> None:
        return None


def _is_fastapi(dotted: str | None, names: tuple[str, ...]) -> bool:
    return (
        dotted is not None and dotted.startswith("fastapi") and dotted.rsplit(".", 1)[-1] in names
    )


def _fastapi_obj(r: R, names: tuple[str, ...], instance: bool) -> bool:
    """外の FastAPI か、FastAPI のリポジトリ自身を読んだときの中の FastAPI か。"""
    kinds = ("ext_instance", "instance") if instance else ("external", "ext_instance", "node")
    return r.kind in kinds and _is_fastapi(r.id, names)


def _kw(call: Call, key: str) -> Expr | None:
    return next((v for k, v in call.kwargs if k == key), None)


class FastAPIAdapter(_Adapter):
    name = "fastapi"

    def prepare(self, facts: list[ModuleFacts], r: Resolver) -> None:
        for module in ("fastapi", "fastapi.exceptions", "starlette.exceptions"):
            for name in ("HTTPException", "WebSocketException"):
                r.exception_classes.add(f"{module}.{name}")

    def _binding_key(self, r: Resolver, expr: Expr, scope: str) -> str | None:
        """変数を、どこで作られたかの名前（モジュール.変数）にそろえる。"""
        if isinstance(expr, Name):
            for s in r.chain(scope):
                b = r._binding(s, expr.id)
                if b is None:
                    continue
                if b.kind == "assign":
                    return f"{s}.{expr.id}"
                if b.kind == "import":
                    return b.imp().target
                return None
        if isinstance(expr, Attr):
            base = r.resolve_expr(expr.base, scope)
            if base.kind == "node" and base.id in r.modules:
                b = r._binding(base.id, expr.attr)
                if b is not None and b.kind == "import":
                    return b.imp().target
                return f"{base.id}.{expr.attr}"
        return None

    @staticmethod
    def _routers(module: ModuleFacts, site: CallFact, router: Expr) -> tuple[Expr, ...]:
        """その登録を囲む for の列挙だけを展開する。同名の別ループを混ぜない。"""
        base = router.base if isinstance(router, Attr) else router
        if isinstance(base, Name):
            for a in reversed(module.assigns):
                if a.scope != site.scope or a.target != base.id or a.line > site.line:
                    continue
                if isinstance(a.value, Elem) and site.line <= a.value.end_line:
                    seq = a.value.base
                    if isinstance(seq, Lit) and seq.items is not None:
                        return tuple(
                            Attr(item, router.attr) if isinstance(router, Attr) else item
                            for item in seq.items
                        )
                    return ()
                break
        return (router,)

    @staticmethod
    def _prefix(r: Resolver, call: Call, scope: str) -> str | None:
        p = _kw(call, "prefix")
        if p is None:
            if any(isinstance(a, Other) and a.text.startswith("**") for a in call.args):
                return None
            return ""
        if isinstance(p, Name) and (alias := r.alias_value(p.id, scope)):
            p = alias[0]
        return p.value if isinstance(p, Str) else None

    def _mounts(
        self,
        r: Resolver,
        key: str | None,
        includes: dict[str, list[CallFact]],
        seen: frozenset[str] = frozenset(),
    ) -> Iterator[tuple[str | None, list[tuple[Call, str]]]]:
        """登録経路ごとに外側から prefix と依存の宣言を集める。"""
        if not key or key in seen:
            yield None, []
            return
        scope, _, var = key.rpartition(".")
        value = r.binding_value(scope, var)
        if isinstance(value, Ann):
            value = value.value
        if not isinstance(value, Call):
            yield None, []
            return
        own = self._prefix(r, value, scope)
        if key not in includes:
            yield own, [(value, scope)]
            return
        for site in includes[key]:
            func = site.call.func
            assert isinstance(func, Attr)
            parent = self._binding_key(r, func.base, site.scope)
            extra = self._prefix(r, site.call, site.scope)
            for prefix, calls in self._mounts(r, parent, includes, seen | {key}):
                path = None
                if prefix is not None and extra is not None and own is not None:
                    path = prefix + extra + own
                yield path, [*calls, (site.call, site.scope), (value, scope)]

    def _dependencies(
        self, r: Resolver, expr: Expr, scope: str, depth: int = 0
    ) -> Iterator[tuple[Call, str]]:
        if depth > 16:
            return
        if isinstance(expr, Call):
            yield expr, scope
        elif isinstance(expr, Ann) and expr.value:
            yield from self._dependencies(r, expr.value, scope, depth + 1)
        elif isinstance(expr, Lit):
            for item in expr.items or ():
                yield from self._dependencies(r, item, scope, depth + 1)
        elif isinstance(expr, Concat):
            for side in (expr.left, expr.right):
                yield from self._dependencies(r, side, scope, depth + 1)
        elif key := self._binding_key(r, expr, scope):
            module, _, name = key.rpartition(".")
            if alias := r.alias_value(name, module):
                yield from self._dependencies(r, *alias, depth + 1)

    @staticmethod
    def _depends_edges(r: Resolver, d: DefFact, calls: list[tuple[Call, str]]) -> Iterator[Edge]:
        for dc, cscope in dict.fromkeys(calls):
            fr = r.resolve_expr(dc.func, cscope)
            if not _fastapi_obj(fr, _DEPENDS_FUNCS, instance=False):
                continue
            dep = dc.args[0] if dc.args else _kw(dc, "dependency")
            if dep is None:
                yield Edge(
                    d.qualname,
                    None,
                    EdgeKind.DEPENDS,
                    EdgeStatus.UNRESOLVED,
                    "depends_implicit",
                    "Depends()",
                    d.line_start,
                )
            else:
                yield from r.edges_for(
                    d.qualname,
                    r.resolve_expr(dep, cscope),
                    EdgeKind.DEPENDS,
                    f"Depends({_text(dep)})",
                    d.line_start,
                )

    @staticmethod
    def _methods(name: str, dec: Call) -> tuple[str, ...]:
        if name == "websocket":
            return ()
        if name != "api_route":
            return (name.upper(),)
        methods = _kw(dec, "methods")
        if not isinstance(methods, Lit) or not methods.strings:
            return ()
        if not all(m.isascii() and m.isalpha() for m in methods.strings):
            return ()
        return tuple(dict.fromkeys(m.upper() for m in methods.strings))

    def _calls_in_annotation(
        self, r: Resolver, ann: Expr, scope: str, depth: int = 0
    ) -> list[tuple[Call, str]]:
        """`Annotated[X, Depends(f)]` と、その別名（`XDep = Annotated[...]`）の中の呼び出し。"""
        if depth > 5:
            return []
        if isinstance(ann, Subscript):
            out: list[tuple[Call, str]] = []
            for it in ann.items:
                if isinstance(it, Call):
                    out.append((it, scope))
                else:
                    out += self._calls_in_annotation(r, it, scope, depth + 1)
            return out
        if isinstance(ann, Name):
            alias = r.alias_value(ann.id, scope)
            if alias is not None:
                return self._calls_in_annotation(r, alias[0], alias[1], depth + 1)
        return []

    def _route(
        self, r: Resolver, d: DefFact, pos: int, dec: Call, includes: dict[str, list[CallFact]]
    ) -> Detected:
        assert isinstance(dec.func, Attr)
        entries: list[EntryPoint] = []
        edges: list[Edge] = []
        key = self._binding_key(r, dec.func.base, d.parent)
        arg = _kw(dec, "path") or (dec.args[0] if dec.args else None)
        methods = self._methods(dec.func.attr, dec)
        fallback = "WS" if dec.func.attr == "websocket" else "ANY"
        name = _kw(dec, "name")
        route_name = d.name if name is None else name.value if isinstance(name, Str) else None
        paths = []
        for prefix, sites in self._mounts(r, key, includes):
            path = prefix + arg.value if isinstance(arg, Str) and prefix is not None else "?"
            paths.append(path)
            for method in methods or (fallback,):
                entries.append(EntryPoint(d.qualname, self.name, "route", method, path, route_name))
            dependencies: list[tuple[Call, str]] = []
            for site, scope in [*sites, (dec, d.parent)]:
                if expr := _kw(site, "dependencies"):
                    dependencies.extend(self._dependencies(r, expr, scope))
            for dep in self._depends_edges(r, d, dependencies):
                edges.append(replace(dep, route_methods=methods or None, route_path=path))
        if pos in d.response_models:
            edge = r.type_edge(d, d.response_models[pos], EdgeKind.RESPONSE_MODEL)
            if methods and len(paths) == 1 and paths[0] != "?":
                edge = replace(edge, route_methods=methods, route_path=paths[0])
            edges.append(edge)
        return entries, edges

    def detect(self, facts: list[ModuleFacts], r: Resolver) -> Detected:
        includes: dict[str, list[CallFact]] = {}
        for m in facts:
            for c in m.calls:
                f = c.call.func
                if not isinstance(f, Attr) or f.attr != "include_router":
                    continue
                router = _kw(c.call, "router") or (c.call.args[0] if c.call.args else None)
                if router is None or not _fastapi_obj(
                    r.resolve_expr(f.base, c.scope), _APP_TYPES, instance=True
                ):
                    continue
                for item in self._routers(m, c, router):
                    if key := self._binding_key(r, item, c.scope):
                        includes.setdefault(key, []).append(c)
        entries: list[EntryPoint] = []
        edges: list[Edge] = []
        for m in facts:
            for d in m.defs:
                if d.kind != "function":
                    continue
                is_route = False
                for pos, dec in enumerate(d.decorators):
                    if not (
                        isinstance(dec, Call)
                        and isinstance(dec.func, Attr)
                        and dec.func.attr in _ROUTE_METHODS
                    ):
                        continue
                    base = r.resolve_expr(dec.func.base, d.parent)
                    if not _fastapi_obj(base, _APP_TYPES, instance=True):
                        continue
                    routes, deps = self._route(r, d, pos, dec, includes)
                    entries.extend(routes)
                    edges.extend(deps)
                    is_route = True
                calls = [(c, d.parent) for c in d.signature_calls]
                for ann in d.param_types.values():
                    annotated = self._calls_in_annotation(r, ann, d.parent)
                    calls.extend(annotated)
                    if not is_route or any(
                        _fastapi_obj(r.resolve_expr(c.func, scope), _DEPENDS_FUNCS, instance=False)
                        for c, scope in annotated
                    ):
                        continue
                    # 引数のモデルは登録先の数によらず一度だけ記録する。
                    t = r.type_of(ann, d.parent)
                    if t.kind == "instance" and t.id is not None:
                        edges.append(
                            Edge(
                                d.qualname,
                                t.id,
                                EdgeKind.DEPENDS,
                                EdgeStatus.RESOLVED,
                                "body",
                                _text(ann),
                                d.line_start,
                            )
                        )
                edges.extend(self._depends_edges(r, d, calls))
        return entries, edges


def _text(e: Expr) -> str:
    return expr_text(e)


class ScriptAdapter(_Adapter):
    """`if __name__ == "__main__":` のあるモジュールを入口にする。"""

    name = "script"

    def detect(self, facts: list[ModuleFacts], r: Resolver) -> Detected:
        return [EntryPoint(m.module, self.name, "main") for m in facts if m.has_main_guard], []


# pytest の組み込みの fixture と、その型
_BUILTIN_FIXTURES = {
    "monkeypatch": "pytest.MonkeyPatch",
    "tmp_path": "pathlib.Path",
    "tmp_path_factory": "pytest.TempPathFactory",
    "tmpdir": "py.path.local",
    "capsys": "pytest.CaptureFixture",
    "capfd": "pytest.CaptureFixture",
    "caplog": "pytest.LogCaptureFixture",
    "request": "pytest.FixtureRequest",
    "recwarn": "pytest.WarningsRecorder",
    "pytestconfig": "pytest.Config",
    "anyio_backend": "builtins.str",
}
_YIELDING = frozenset({"Generator", "Iterator", "AsyncGenerator", "AsyncIterator"})


class PytestAdapter(_Adapter):
    """テスト関数を入口にし、fixture を引数の名前で結ぶ（pytest の DI）。"""

    name = "pytest"

    def prepare(self, facts: list[ModuleFacts], r: Resolver) -> None:
        """テストと fixture の引数に、fixture の型を教える（結ぶ前に呼ぶ）。"""
        for m, d, visible in self._targets(facts, r):
            params = d.params[1:] if r.is_class(d.parent) else d.params
            for p in params:
                if p in d.param_types:
                    continue
                target = visible.get(p)
                if target and target != d.qualname:
                    fx = r.defs[target]
                    ret = fx.returns
                    if (
                        isinstance(ret, Subscript)
                        and ret.items
                        and (_text(ret.base).rsplit(".", 1)[-1] in _YIELDING)
                    ):
                        ret = ret.items[0]
                    if ret is not None:
                        t = r.type_of(ret, fx.parent)
                        if t.kind != "unresolved":
                            r.param_hints[(d.qualname, p)] = t
                elif p in _BUILTIN_FIXTURES:
                    r.param_hints[(d.qualname, p)] = R("ext_instance", id=_BUILTIN_FIXTURES[p])

    def _targets(
        self, facts: list[ModuleFacts], r: Resolver
    ) -> Iterator[tuple[ModuleFacts, DefFact, dict[str, str]]]:
        """(モジュール, テストか fixture の関数, 見える fixture) を返す。"""
        fixtures: dict[str, dict[str, str]] = {}
        for m in facts:
            for d in m.defs:
                if d.kind == "function":
                    n = self._fixture_name(r, d)
                    if n:
                        fixtures.setdefault(m.module, {})[n] = d.qualname
        for m in facts:
            visible: dict[str, str] = {}
            for c in reversed(self._conftests(m.module, m.is_package)):
                visible |= fixtures.get(c, {})
            visible |= fixtures.get(m.module, {})
            for d in m.defs:
                if d.kind == "function" and (
                    self._is_entry(m, d, r) or self._fixture_name(r, d) is not None
                ):
                    yield m, d, visible

    def _is_entry(self, m: ModuleFacts, d: DefFact, r: Resolver) -> bool:
        if not (self._is_test_module(m) and d.name.startswith("test")):
            return False
        if d.parent == m.module:
            return True
        cls = r.defs.get(d.parent)
        return (
            cls is not None
            and cls.kind == "class"
            and cls.name.startswith("Test")
            and (cls.parent == m.module)
        )

    @staticmethod
    def _is_test_module(m: ModuleFacts) -> bool:
        base = m.path.rsplit("/", 1)[-1]
        return base.startswith("test_") or base.endswith("_test.py")

    @staticmethod
    def _fixture_name(r: Resolver, d: DefFact) -> str | None:
        for dec in d.decorators:
            target = dec.func if isinstance(dec, Call) else dec
            rt = r.resolve_expr(target, d.parent)
            if rt.kind in ("external", "ext_instance") and rt.id in (
                "pytest.fixture",
                "pytest.yield_fixture",
            ):
                name = _kw(dec, "name") if isinstance(dec, Call) else None
                return name.value if isinstance(name, Str) else d.name
        return None

    @staticmethod
    def _conftests(module: str, is_package: bool) -> list[str]:
        prefix, name = split_prefix(module)
        parts = name.split(".") if is_package else name.split(".")[:-1]
        out: list[str] = []
        while True:
            out.append(prefix + ".".join([*parts, "conftest"]))
            if not parts:
                return out
            parts = parts[:-1]

    def detect(self, facts: list[ModuleFacts], r: Resolver) -> Detected:
        entries: list[EntryPoint] = []
        edges: list[Edge] = []
        for m, d, visible in self._targets(facts, r):
            if self._is_entry(m, d, r):
                entries.append(EntryPoint(d.qualname, self.name, "test"))
            params = d.params[1:] if r.is_class(d.parent) else d.params
            for p in params:
                target = visible.get(p)
                if target and target != d.qualname:
                    edges.append(
                        Edge(
                            d.qualname,
                            target,
                            EdgeKind.DEPENDS,
                            EdgeStatus.RESOLVED,
                            "fixture",
                            p,
                            d.line_start,
                        )
                    )
        return entries, edges


class AlembicAdapter(_Adapter):
    """alembic の移行（versions/ の upgrade・downgrade）と env.py を入口にする。"""

    name = "alembic"

    def detect(self, facts: list[ModuleFacts], r: Resolver) -> Detected:
        entries: list[EntryPoint] = []
        env_dirs: set[str] = set()
        for m in facts:
            parts = m.path.split("/")
            if len(parts) < 2 or parts[-2] != "versions":
                continue
            if r._binding(m.module, "revision") is None:
                continue
            env_dirs.add("/".join(parts[:-2]))
            for d in m.defs:
                if d.parent == m.module and d.name in ("upgrade", "downgrade"):
                    entries.append(EntryPoint(d.qualname, self.name, "migration"))
        for m in facts:
            if m.path.rsplit("/", 1)[-1] == "env.py" and m.path.rpartition("/")[0] in env_dirs:
                entries.append(EntryPoint(m.module, self.name, "env"))
        return entries, []


_PYDANTIC_HOOKS = frozenset(
    {
        "field_validator",
        "model_validator",
        "validator",
        "root_validator",
        "computed_field",
        "field_serializer",
        "model_serializer",
    }
)


class PydanticAdapter(_Adapter):
    """pydantic の validator などは、モデルを作るときや出すときに pydantic が呼ぶ。"""

    name = "pydantic"

    def detect(self, facts: list[ModuleFacts], r: Resolver) -> Detected:
        edges: list[Edge] = []
        for m in facts:
            for d in m.defs:
                if d.kind != "function" or not r.is_class(d.parent):
                    continue
                for dec in d.decorators:
                    target = dec.func if isinstance(dec, Call) else dec
                    rt = r.resolve_expr(target, r.defs[d.parent].parent)
                    if (
                        rt.kind in ("external", "ext_instance")
                        and rt.id is not None
                        and rt.id.startswith("pydantic")
                        and rt.id.rsplit(".", 1)[-1] in _PYDANTIC_HOOKS
                    ):
                        edges.append(
                            Edge(
                                d.parent,
                                d.qualname,
                                EdgeKind.DEPENDS,
                                EdgeStatus.RESOLVED,
                                "pydantic",
                                _text(target),
                                d.line_start,
                            )
                        )
                        break
        return [], edges


class LibraryAdapter(_Adapter):
    """ライブラリの公開の API（いちばん上のパッケージの __init__ が出す名前）を入口にする。"""

    name = "library"

    def detect(self, facts: list[ModuleFacts], r: Resolver) -> Detected:
        entries: list[EntryPoint] = []
        seen: set[str] = set()
        for m in facts:
            if not m.is_package or "." in m.module:
                continue
            for imp in m.imports:
                if not imp.raw.startswith(".") or imp.star:
                    continue
                t = r.resolve_target(imp.target)
                if t.kind != "node" or t.id is None or t.id not in r.defs or t.id in seen:
                    continue
                seen.add(t.id)
                entries.append(EntryPoint(t.id, self.name, "public_api"))
                if r.is_class(t.id):
                    for q, d in r.defs.items():
                        if (
                            d.parent == t.id
                            and d.kind == "function"
                            and (not d.name.startswith("_") or d.name in ("__init__", "__call__"))
                        ):
                            entries.append(EntryPoint(q, self.name, "public_api"))
        return entries, []


def _dec_target(dec: Expr) -> Expr:
    return dec.func if isinstance(dec, Call) else dec


class CliAdapter(_Adapter):
    """typer の `@app.command()` と click の `@click.command()` などを入口にする。"""

    name = "cli"

    @staticmethod
    def _click_decorated(r: Resolver, qual: str) -> bool:
        d = r.defs.get(qual)
        if d is None:
            return False
        for dec in d.decorators:
            t = r.resolve_expr(_dec_target(dec), d.parent)
            if t.kind in ("external", "ext_instance") and (t.id or "").startswith("click."):
                return True
        return False

    def detect(self, facts: list[ModuleFacts], r: Resolver) -> Detected:
        entries: list[EntryPoint] = []
        for m in facts:
            for d in m.defs:
                if d.kind != "function":
                    continue
                for dec in d.decorators:
                    target = _dec_target(dec)
                    framework: str | None = None
                    rt = r.resolve_expr(target, d.parent)
                    if rt.kind in ("external", "ext_instance") and rt.id in (
                        "click.command",
                        "click.group",
                    ):
                        framework = "click"
                    elif isinstance(target, Attr) and target.attr in (
                        "command",
                        "callback",
                        "group",
                    ):
                        base = r.resolve_expr(target.base, d.parent)
                        base_id = base.id or ""
                        if base.kind == "ext_instance" and base_id.startswith("typer"):
                            framework = "typer"
                        elif base.kind == "ext_instance" and base_id.startswith("click"):
                            framework = "click"
                        elif base.kind == "node" and self._click_decorated(r, base_id):
                            framework = "click"  # @cli.command() の cli が click の group
                    if framework:
                        entries.append(EntryPoint(d.qualname, framework, "command"))
                        break
        return entries, []


class ProjectScriptsAdapter(_Adapter):
    """pyproject.toml の [project.scripts] に書かれた関数を入口にする。"""

    name = "project_scripts"

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def detect(self, facts: list[ModuleFacts], r: Resolver) -> Detected:
        entries: list[EntryPoint] = []
        for p in sorted(self.root.rglob("pyproject.toml")):
            rel = p.relative_to(self.root)
            if any(part in SKIP_DIRS or part.startswith(".") for part in rel.parts[:-1]):
                continue
            try:
                data = tomllib.loads(p.read_text())
            except (tomllib.TOMLDecodeError, UnicodeDecodeError):
                continue
            scripts = data.get("project", {}).get("scripts", {})
            prefix = project_prefix(self.root, p.parent)
            for spec in scripts.values():
                mod, _, attr = str(spec).partition(":")
                if prefix + mod in r.modules:  # 名前がぶつかって前置きが付いたプロジェクト
                    mod = prefix + mod
                t = r.resolve_target(f"{mod}.{attr.split('.')[0]}" if attr else mod)
                if t.kind == "node" and t.id is not None and t.id in r.defs:
                    entries.append(EntryPoint(t.id, self.name, "script"))
        return entries, []
