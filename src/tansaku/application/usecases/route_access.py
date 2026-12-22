"""登録先ごとの依存と、本文から確認できる条件だけを章に残す（ADR 0104）。"""

import ast
import re
from collections import Counter, defaultdict
from functools import cache
from typing import Any

from tansaku.application.usecases import scope_policy
from tansaku.application.usecases.inout import receives
from tansaku.application.usecases.source_tool import Reader
from tansaku.domain.map import CodeMap, Edge, EdgeKind, EdgeStatus, EntryPoint

UNKNOWN = "ログインの要否と利用できる人は未確認です。"


def _value(expr: ast.expr, values: dict[str, ast.expr]) -> ast.expr:
    return values.get(expr.id, expr) if isinstance(expr, ast.Name) else expr


def _field(expr: ast.expr, values: dict[str, ast.expr]) -> str | None:
    match _value(expr, values):
        case ast.Attribute(attr="method"):
            return "method"
        case ast.Attribute(value=base, attr="name"):
            match _value(base, values):
                case (
                    ast.Subscript(slice=ast.Constant(value="route"))
                    | ast.Call(
                        func=ast.Attribute(attr="get"), args=[ast.Constant(value="route"), *_]
                    )
                    | ast.Attribute(attr="route")
                    | ast.Name(id="route")
                ):
                    return "name"
    return None


def _membership(test: ast.expr, route: EntryPoint, values: dict[str, ast.expr]) -> str:
    if not isinstance(test, ast.Compare) or len(test.ops) != 1:
        return ""
    field = _field(test.left, values)
    actual = route.route_name if field == "name" else route.method if field == "method" else None
    rhs = test.comparators[0]
    if not isinstance(test.ops[0], (ast.In, ast.NotIn)):
        return ""
    names = scope_policy.strings(rhs, values)
    if not actual or names is None:
        return ""
    matches = (actual in names) == isinstance(test.ops[0], ast.In)
    return "（記載値に照らすと" + ("該当" if matches else "非該当") + "）"


def _method_value(expr: ast.AST, method: str | None, values: dict[str, ast.expr]) -> str | None:
    match expr:
        case ast.Subscript(value=base, slice=ast.Attribute(attr="method")):
            pass
        case ast.Call(
            func=ast.Attribute(value=base, attr="get"), args=[ast.Attribute(attr="method"), *_]
        ):
            pass
        case _:
            return None
    table = _value(base, values)
    if isinstance(table, ast.Dict):
        for key, value in zip(table.keys, table.values):
            if (
                isinstance(key, ast.Constant)
                and key.value == method
                and isinstance(value, (ast.Name, ast.Attribute, ast.Constant))
            ):
                return ast.unparse(value)[:80]
    return None


def _conditions(src: scope_policy.Source, route: EntryPoint) -> list[str]:
    """条件と直接書かれた対応表を拾う。分岐の実行や最終的な許可は推測しない。"""
    values = src.constants.copy()
    fn = src.function
    facts: list[str] = []
    top = set(fn.body)
    pending: list[ast.AST] = list(reversed(fn.body))
    while pending and len(facts) < 6:
        expr = pending.pop()
        if isinstance(expr, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        if expr in top and (pair := scope_policy.assignment(expr)):
            values[pair[0]] = pair[1]
        pending.extend(reversed(list(ast.iter_child_nodes(expr))))
        if isinstance(expr, ast.If) and any(
            isinstance(a, ast.expr) and _field(a, values) for a in ast.walk(expr.test)
        ):
            condition = ast.unparse(expr.test)
            if len(condition) <= 140:
                note = _membership(expr.test, route, values)
                if isinstance(expr.body[0], ast.Return):
                    note += " ならこの依存から戻る"
                elif isinstance(expr.body[0], ast.Expr) and isinstance(
                    expr.body[0].value, ast.Call
                ):
                    call = expr.body[0].value
                    # 複合式は別メソッドの対応表などを含む。呼び先だけを示す。
                    simple = not call.keywords and all(
                        isinstance(arg, (ast.Name, ast.Constant, ast.Attribute))
                        for arg in call.args
                    )
                    action = ast.unparse(call if simple else call.func)
                    if len(action) <= 80:
                        note += f" なら `{action}` を呼ぶ"
                facts.append(f"条件 `{condition}`{note}")
        if selected := _method_value(expr, route.method, values):
            facts.append(f"HTTP メソッド {route.method} の対応値 `{selected}`")
    return facts


def evidence(graph: CodeMap, entry: str | None, read: Reader | None) -> str | None:
    routes = [p for p in graph.entry_points if p.node_id == entry and p.framework == "fastapi"]
    if not routes or entry is None:
        return None
    nodes = {n.id: n for n in graph.nodes}
    out: dict[str, list[Edge]] = defaultdict(list)
    calls: dict[str, dict[tuple[int, str], str]] = defaultdict(dict)
    route_imports = set()
    for e in graph.edges:
        if (
            e.kind == EdgeKind.IMPORTS
            and e.status == EdgeStatus.EXTERNAL
            and e.target == "fastapi.routing.APIRoute"
        ):
            route_imports.add(e.src)
        if (
            read is not None
            and e.kind == EdgeKind.CALLS
            and e.status == EdgeStatus.RESOLVED
            and e.raw
            and e.dst
        ):
            calls[e.src][e.line, e.raw] = e.dst
        if e.kind == EdgeKind.DEPENDS and e.status == EdgeStatus.RESOLVED:
            out[e.src].append(e)

    @cache
    def module(path: str) -> ast.Module | None:
        if read is None:
            return None
        try:
            return ast.parse(read(path))
        except (SyntaxError, ValueError, RecursionError, OSError, KeyError):
            return None

    @cache
    def lookup(key: str) -> scope_policy.Source | None:
        node = nodes.get(key)
        if node and (tree := module(node.path)):
            return scope_policy.source(tree, node)
        return None

    direct = out[entry]
    lines = []
    counts = Counter((p.method, p.path) for p in routes)
    for route in dict.fromkeys(routes):
        out[entry] = [
            e
            for e in direct
            if (not e.route_methods or route.method in e.route_methods)
            and (not e.route_path or e.route_path == route.path)
        ]
        deps = dict.fromkeys(
            d.id
            for d in receives(out, entry)
            if d.kind == "depends" and d.id is not None and d.id in nodes
        )
        label = f"{route.method} {route.path}"
        names = "、".join(f"`{key}`" for key in deps)
        if counts[route.method, route.path] > 1:
            lines.append(f"{label} は登録先ごとの適用が未確認です。")
            if names:
                lines.append(f"依存候補は{names}です。")
            continue
        if not names:
            if len(routes) > 1:
                lines.append(f"{label} の依存は未確認です。")
            continue
        lines.append(f"{label}（ルート名 {route.route_name or '未確認'}）の依存先は{names}です。")
        methods = next((e.route_methods for e in out[entry] if e.route_methods), ())
        if not methods and route.method and route.method not in ("ANY", "WS"):
            methods = (route.method,)
        confirmed = False
        for key in deps:
            src = lookup(key)
            if not src:
                continue
            if result := scope_policy.requirement(
                src,
                route.route_name,
                methods,
                calls[key],
                lookup,
                nodes[key].parent in route_imports,
            ):
                lines.append(result)
                confirmed = True
            elif facts := _conditions(src, route):
                lines.append(f"`{key}` の認可に関係しうる記述は" + "、".join(facts) + "です。")
        if not confirmed:
            lines.append(UNKNOWN)
    return "".join(lines) or UNKNOWN


_PUBLIC = re.compile(
    r"(?:誰でも|だれでも)(?:使|利用|操作|アクセス|実行)|(?:認証|認可|ログイン|権限)(?:は|が|を)?"
    r"(?:求めません|確認しません|不要|なし|無し|しなくても|していなくても|いらな|要らな|必要(?:ありません|ない|なく|としません))"
    r"|(?:一般|全体に)?公開(?:API|エンドポイント|ルート|されてい|です)"
)


def _review(value: Any, fallback: str) -> Any:
    if isinstance(value, str):
        parts = re.split(r"(?<=[。！？\n])", value)
        return "".join(p for p in parts if not _PUBLIC.search(p)) or (fallback if value else "")
    if isinstance(value, list):
        return [_review(item, fallback) for item in value]
    if isinstance(value, dict):
        return {k: v if k == "node_id" else _review(v, fallback) for k, v in value.items()}
    return value


def apply(pack: dict[str, Any], payload: dict[str, Any]) -> None:
    """保存時と旧版の表示時に同じ根拠を使い、続きの説明にも公開の断定を残さない。"""
    if "access_evidence" not in pack:
        return
    if "access" in payload:
        payload["access"] = pack["access_evidence"]
    fallback = (
        UNKNOWN if UNKNOWN in pack["access_evidence"] else "この入口の利用条件を参照してください。"
    )
    for key in ("intro", "flow", "steps", "pitfalls", "questions", "prerequisites"):
        if key in payload:
            payload[key] = _review(payload[key], fallback)
