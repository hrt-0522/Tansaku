"""フレームワークのアダプター：入口を見つけ、フレームワークが呼ぶつながりを足す。"""

from __future__ import annotations

from ..domain import DEPENDS, Edge, EntryPoint
from ..facts import Attr, Call, ModuleFacts, Name, Str, Subscript
from ..resolver import Resolver

_ROUTE_METHODS = {"get", "post", "put", "delete", "patch", "options", "head", "trace",
                  "api_route", "websocket"}
_APP_TYPES = ("FastAPI", "APIRouter")
_DEPENDS = ("Depends", "Security")


def _is_fastapi(dotted: str | None, names: tuple[str, ...]) -> bool:
    return bool(dotted) and dotted.startswith("fastapi") and dotted.rsplit(".", 1)[-1] in names


def _kw(call: Call, key: str):
    return next((v for k, v in call.kwargs if k == key), None)


class FastAPIAdapter:
    name = "fastapi"

    def _router_key(self, r: Resolver, expr, scope: str) -> str | None:
        """ルーターの変数を、どこで作られたかの名前（モジュール.変数）にそろえる。"""
        if isinstance(expr, Name):
            for s in r.chain(scope):
                b = r._binding(s, expr.id)
                if b is None:
                    continue
                if b.kind == "assign":
                    return f"{r.module_of(s)}.{expr.id}"
                if b.kind == "import":
                    return b.target.target
                return None
        if isinstance(expr, Attr):
            base = r.resolve_expr(expr.base, scope)
            if base.kind == "node" and base.id in r.modules:
                b = r._binding(base.id, expr.attr)
                if b is not None and b.kind == "import":
                    return b.target.target
                return f"{base.id}.{expr.attr}"
        return None

    def _own_prefix(self, r: Resolver, key: str) -> str:
        mod, _, var = key.rpartition(".")
        value = r.binding_value(mod, var) if mod in r.modules else None
        if isinstance(value, Call):
            p = _kw(value, "prefix")
            if isinstance(p, Str):
                return p.value
        return ""

    def _calls_in_annotation(self, r: Resolver, ann, scope: str, depth: int = 0
                             ) -> list[tuple[Call, str]]:
        """`Annotated[X, Depends(f)]` と、その別名（`XDep = Annotated[...]`）の中の呼び出し。"""
        if depth > 5:
            return []
        if isinstance(ann, Subscript):
            out = []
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

    def detect(self, facts: list[ModuleFacts], r: Resolver):
        include_prefix: dict[str, str] = {}
        for m in facts:
            for c in m.calls:
                f = c.call.func
                if isinstance(f, Attr) and f.attr == "include_router" and c.call.args:
                    key = self._router_key(r, c.call.args[0], c.scope)
                    p = _kw(c.call, "prefix")
                    if key:
                        include_prefix[key] = p.value if isinstance(p, Str) else ""
        entries, edges = [], []
        for m in facts:
            for d in m.defs:
                if d.kind != "function":
                    continue
                for dec in d.decorators:
                    if not (isinstance(dec, Call) and isinstance(dec.func, Attr)
                            and dec.func.attr in _ROUTE_METHODS):
                        continue
                    base = r.resolve_expr(dec.func.base, d.parent)
                    if base.kind != "ext_instance" or not _is_fastapi(base.id, _APP_TYPES):
                        continue
                    path = dec.args[0].value if dec.args and isinstance(dec.args[0], Str) else (
                        _kw(dec, "path").value if isinstance(_kw(dec, "path"), Str) else "?")
                    key = self._router_key(r, dec.func.base, d.parent) or ""
                    prefix = include_prefix.get(key, "") + self._own_prefix(r, key)
                    method = {"api_route": "ANY", "websocket": "WS"}.get(
                        dec.func.attr, dec.func.attr.upper())
                    entries.append(EntryPoint(d.qualname, self.name, "route", method,
                                              prefix + path))
                calls = [(c, d.parent) for c in d.signature_calls]
                for ann in d.param_types.values():
                    calls += self._calls_in_annotation(r, ann, d.parent)
                for c, cscope in dict.fromkeys(calls):  # 同じ呼び出しは 1 回
                    fr = r.resolve_expr(c.func, cscope)
                    if fr.kind not in ("external", "ext_instance") or not _is_fastapi(
                        fr.id, _DEPENDS
                    ):
                        continue
                    dep = c.args[0] if c.args else _kw(c, "dependency")
                    if dep is None:
                        edges.append(Edge(d.qualname, None, DEPENDS, "unresolved",
                                          "depends_implicit", "Depends()", d.line_start))
                        continue
                    rd = r.resolve_expr(dep, cscope)
                    edges += r.edges_for(d.qualname, rd, DEPENDS, f"Depends({_text(dep)})",
                                         d.line_start)
        return entries, edges


def _text(e) -> str:
    from ..resolver import expr_text

    return expr_text(e)


class ScriptAdapter:
    """`if __name__ == "__main__":` のあるモジュールを入口にする。"""

    name = "script"

    def detect(self, facts: list[ModuleFacts], r: Resolver):
        return [EntryPoint(m.module, self.name, "main") for m in facts if m.has_main_guard], []
