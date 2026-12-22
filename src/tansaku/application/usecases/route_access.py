"""登録先ごとの依存と、本文から確認できる条件だけを章に残す（ADR 0103）。"""

import ast
import re
from collections import Counter, defaultdict
from functools import cache
from typing import Any

from tansaku.application.usecases.inout import receives
from tansaku.application.usecases.source_tool import Reader
from tansaku.domain.map import CodeMap, Edge, EdgeKind, EdgeStatus, EntryPoint, Node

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
    literals = _value(rhs, values)
    if not actual or not isinstance(literals, (ast.Set, ast.Tuple, ast.List)):
        return ""
    names = set()
    for v in literals.elts:
        if not isinstance(v, ast.Constant) or not isinstance(v.value, str):
            return ""
        names.add(v.value)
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


def _conditions(tree: ast.Module, node: Node, route: EntryPoint) -> list[str]:
    """条件と直接書かれた対応表を拾う。分岐の実行や最終的な許可は推測しない。"""
    values: dict[str, ast.expr] = {}

    def remember(stmt: ast.AST) -> None:
        match stmt:
            case (
                ast.Assign(targets=[ast.Name(id=name)], value=value)
                | ast.AnnAssign(target=ast.Name(id=name), value=ast.expr() as value)
            ):
                values[name] = value

    for stmt in tree.body:
        remember(stmt)
    fn = next(
        (
            f
            for f in ast.walk(tree)
            if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
            and f.lineno == node.line_start
            and f.name == node.name
        ),
        None,
    )
    if not fn:
        return []
    facts: list[str] = []
    top = set(fn.body)
    pending: list[ast.AST] = list(reversed(fn.body))
    while pending and len(facts) < 6:
        expr = pending.pop()
        if isinstance(expr, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        if expr in top:
            remember(expr)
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
    for e in graph.edges:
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
        for key in deps:
            node = nodes[key]
            tree = module(node.path)
            if tree and (facts := _conditions(tree, node, route)):
                lines.append(f"`{key}` の認可に関係しうる記述は" + "、".join(facts) + "です。")
    return "".join(lines) + UNKNOWN


_PUBLIC = re.compile(
    r"(?:誰でも|だれでも)(?:使|利用|操作|アクセス|実行)|(?:認証|認可|ログイン|権限)(?:は|が|を)?"
    r"(?:不要|なし|無し|しなくても|していなくても|いらな|要らな|必要(?:ありません|ない|なく|としません))"
    r"|(?:一般|全体に)?公開(?:API|エンドポイント|ルート|されてい|です)"
)


def _review(value: Any) -> Any:
    if isinstance(value, str):
        parts = re.split(r"(?<=[。！？\n])", value)
        return "".join(p for p in parts if not _PUBLIC.search(p)) or (UNKNOWN if value else "")
    if isinstance(value, list):
        return [_review(item) for item in value]
    if isinstance(value, dict):
        return {k: v if k == "node_id" else _review(v) for k, v in value.items()}
    return value


def apply(pack: dict[str, Any], payload: dict[str, Any]) -> None:
    """保存時と旧版の表示時に同じ根拠を使い、続きの説明にも公開の断定を残さない。"""
    if "access_evidence" not in pack:
        return
    if "access" in payload:
        payload["access"] = pack["access_evidence"]
    for key in ("intro", "flow", "steps", "pitfalls", "questions", "prerequisites"):
        if key in payload:
            payload[key] = _review(payload[key])
