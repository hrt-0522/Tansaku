"""ルートを受け取る判定関数の早期 return とメソッド集合だけを照合する。"""

import ast
from collections.abc import Callable
from dataclasses import dataclass

from tansaku.domain.map import Node

type Function = ast.FunctionDef | ast.AsyncFunctionDef
type Values = dict[str, ast.expr]


def assignment(stmt: ast.AST) -> tuple[str, ast.expr] | None:
    match stmt:
        case (
            ast.Assign(targets=[ast.Name(id=name)], value=value)
            | ast.AnnAssign(target=ast.Name(id=name), value=ast.expr() as value)
        ):
            return name, value
    return None


@dataclass
class Source:
    function: Function
    constants: Values


def source(tree: ast.Module, node: Node) -> Source | None:
    constants = dict(pair for s in tree.body if (pair := assignment(s)))
    for f in ast.walk(tree):
        if (
            isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
            and f.lineno == node.line_start
            and f.name == node.name
        ):
            return Source(f, constants)
    return None


def strings(expr: ast.expr, values: Values) -> set[str] | None:
    if isinstance(expr, ast.Name):
        expr = values.get(expr.id, expr)
    match expr:
        case ast.Call(func=ast.Name(id="frozenset"), args=[items], keywords=[]):
            expr = items
    if not isinstance(expr, (ast.Set, ast.Tuple, ast.List)):
        return None
    names = set()
    for item in expr.elts:
        if not isinstance(item, ast.Constant) or not isinstance(item.value, str):
            return None
        names.add(item.value)
    return names


def _method_scope(
    choice: ast.IfExp, arg: str, constants: Values, methods: tuple[str, ...]
) -> str | None:
    """(route.methods or set()) <= 定数 の両側が分かる場合だけ選ぶ。"""
    match choice.test:
        case ast.Compare(
            left=ast.BoolOp(
                op=ast.Or(),
                values=[
                    ast.Attribute(value=ast.Name(id=base), attr="methods"),
                    ast.Call(func=ast.Name(id="set"), args=[], keywords=[]),
                ],
            ),
            ops=[ast.LtE()],
            comparators=[group],
        ) if base == arg:
            safe = strings(group, constants)
            if safe is not None and methods:
                value = choice.body if safe.issuperset(methods) else choice.orelse
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    return f"必要な範囲は `{value.value}`"
    return None


def _selection(src: Source, route_name: str | None, methods: tuple[str, ...]) -> str | None:
    """名前の例外を記載順に調べる。未解決の例外を飛ばして既定値を選ばない。"""
    fn = src.function
    if len(fn.args.args) != 1 or fn.decorator_list or not route_name:
        return None
    arg = fn.args.args[0].arg
    for stmt in fn.body:
        match stmt:
            case ast.Expr(value=ast.Constant(value=str())):
                continue
            case ast.If(
                test=ast.Compare(
                    left=ast.Attribute(value=ast.Name(id=base), attr="name"),
                    ops=[ast.In()],
                    comparators=[group],
                ),
                body=[ast.Return(value=ast.Constant(value=value))],
                orelse=[],
            ) if base == arg:
                names = strings(group, src.constants)
                if names is None:
                    return None
                if route_name in names:
                    if value is None:
                        return "公開例外（この検査では範囲の指定なし）"
                    return f"必要な範囲は `{value}`" if isinstance(value, str) else None
            case ast.Return(value=ast.IfExp() as choice):
                return _method_scope(choice, arg, src.constants, methods)
            case _:
                return None
    return None


def _checked(body: list[ast.stmt], name: str) -> bool:
    """None で抜け、同じ変数を渡した検査の失敗で拒否する形。"""
    skipped = False
    for stmt in body:
        if (pair := assignment(stmt)) and pair[0] == name:
            return False
        if isinstance(stmt, (ast.Return, ast.Raise)):
            return False
        if not isinstance(stmt, ast.If):
            continue
        match stmt.test:
            case ast.Compare(
                left=ast.Name(id=n), ops=[ast.Is()], comparators=[ast.Constant(value=None)]
            ) if n == name:
                skipped = isinstance(stmt.body[0], ast.Return)
                continue
        if skipped and isinstance(stmt.body[0], ast.Raise):
            test = stmt.test
            # 「利用者がいない、または検査に失敗」の場合も拒否する。
            terms = (
                test.values
                if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or)
                else [test]
            )
            for term in terms:
                match term:
                    case ast.UnaryOp(
                        op=ast.Not(), operand=ast.Call(func=ast.Attribute(), args=[ast.Name(id=n)])
                    ) if n == name:
                        return True
    return False


def requirement(
    fn: Function,
    route_name: str | None,
    methods: tuple[str, ...],
    calls: dict[tuple[int, str], str],
    lookup: Callable[[str], Source | None],
) -> str | None:
    """地図で解決済みの一段だけをたどる。名前だけで判定関数を選ばない。"""
    routes = set()
    for i, stmt in enumerate(fn.body):
        pair = assignment(stmt)
        if not pair:
            continue
        name, value = pair
        routes.discard(name)
        match value:
            case ast.Call(
                func=ast.Attribute(value=ast.Attribute(attr="scope"), attr="get"),
                args=[ast.Constant(value="route"), *_],
            ):
                routes.add(name)
            case ast.Call(func=func, args=[ast.Name(id=arg)], keywords=[]) if arg in routes:
                target = calls.get((value.lineno, ast.unparse(func)))
                if not target or not _checked(fn.body[i + 1 :], name):
                    continue
                src = lookup(target)
                if src and (selected := _selection(src, route_name, methods)):
                    return f"`{target}` の判定で、{selected}です。"
    return None
