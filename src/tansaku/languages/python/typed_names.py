"""解説のソース断片から「型名.メンバー」を確かめる。地図や実行環境は変更しない。"""

import ast
from textwrap import dedent

_FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)
_NESTED = (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


def _parse(source: str) -> list[ast.stmt]:
    try:
        return ast.parse(source).body
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return []  # 行数制限で切れた断片など


def _bind_import(stmt: ast.Import | ast.ImportFrom, names: dict[str, str]) -> None:
    for item in stmt.names:
        if isinstance(stmt, ast.ImportFrom):
            key = item.asname or item.name
            if item.name == "*":
                names.clear()
            elif stmt.level:
                names.pop(key, None)
            else:
                names[key] = f"{stmt.module}.{item.name}"
        else:
            head = item.name.split(".")[0]
            names[item.asname or head] = item.name if item.asname else head


def module_imports(source: str) -> dict[str, str]:
    """関数の抜粋から外れるモジュール直下の import。上書きされた名前は使わない。"""
    names: dict[str, str] = {}
    for stmt in _parse(source):
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            _bind_import(stmt, names)
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.pop(stmt.name, None)
        else:
            for node in ast.walk(stmt):
                if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
                    names.pop(node.id, None)
                elif isinstance(node, ast.alias):
                    if node.name == "*":
                        names.clear()
                    names.pop(node.asname or node.name.split(".")[0], None)
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    names.pop(node.name, None)
    return names


def _qualified(expr: ast.expr, names: dict[str, str]) -> str | None:
    if isinstance(expr, ast.Name):
        return names.get(expr.id)
    if isinstance(expr, ast.Attribute) and isinstance(expr.value, ast.Name):
        module = names.get(expr.value.id)
        if module:
            return f"{module}.{expr.attr}"
    return None


def _annotation(expr: ast.expr | None, names: dict[str, str]) -> str | None:
    if isinstance(expr, ast.Name):
        return names.get(expr.id, expr.id).split(".")[-1]
    if isinstance(expr, ast.Attribute) and _qualified(expr, names):
        return expr.attr
    return None


def typed_names(source: str, imports: dict[str, str], defined: set[str]) -> set[str]:
    found: set[str] = set()
    classes = {"pathlib.Path", *defined}

    def scan(
        body: list[ast.stmt], names: dict[str, str], types: dict[str, str], owner: str = ""
    ) -> None:
        for stmt in body:
            if isinstance(stmt, ast.ClassDef):
                classes.add(stmt.name)
                names[stmt.name] = stmt.name
                types.pop(stmt.name, None)
                scan(stmt.body, names.copy(), {}, stmt.name)
                continue
            if isinstance(stmt, _FUNCTION):
                params = stmt.args.posonlyargs + stmt.args.args
                local = names.copy()
                args = {}
                for variadic in (stmt.args.vararg, stmt.args.kwarg):
                    if variadic:
                        local.pop(variadic.arg, None)
                for arg in params + stmt.args.kwonlyargs:
                    local.pop(arg.arg, None)
                    if typ := _annotation(arg.annotation, names):
                        args[arg.arg] = typ
                if owner:
                    found.add(f"{owner}.{stmt.name}")
                    if params and params[0].arg == "self" and not stmt.decorator_list:
                        args["self"] = owner
                names.pop(stmt.name, None)
                types.pop(stmt.name, None)
                scan(stmt.body, local, args)
                continue
            if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                _bind_import(stmt, names)
                for item in stmt.names:
                    types.pop(item.asname or item.name.split(".")[0], None)
                continue
            # 分岐の合流や内包表記の内側には型を持ち込まない。
            if not isinstance(stmt, (ast.Expr, ast.Return, ast.Assign, ast.AnnAssign)):
                types.clear()
                names.clear()
                continue
            nodes = list(ast.walk(stmt))
            if any(isinstance(n, (ast.NamedExpr, *_NESTED)) for n in nodes):
                types.clear()
                names.clear()
                continue
            for node in nodes:
                if (
                    isinstance(node, ast.Attribute)
                    and isinstance(node.value, ast.Name)
                    and (typ := types.get(node.value.id))
                    and typ != "Any"
                ):
                    found.add(f"{typ}.{node.attr}")
            if not isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                continue
            typ = None
            if isinstance(stmt, ast.AnnAssign):
                typ = _annotation(stmt.annotation, names)
            elif isinstance(stmt.value, ast.Call):
                ctor = _qualified(stmt.value.func, names)
                if ctor and ctor in classes:
                    typ = ctor.split(".")[-1]
            elif isinstance(stmt.value, ast.Name):
                typ = types.get(stmt.value.id)
            targets = [stmt.target] if isinstance(stmt, ast.AnnAssign) else stmt.targets
            for target in targets:
                for part in ast.walk(target):
                    if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store):
                        types.pop(part.id, None)
                        names.pop(part.id, None)
                if isinstance(target, ast.Name):
                    if owner:
                        found.add(f"{owner}.{target.id}")
                    if typ:
                        types[target.id] = typ

    try:
        scan(_parse(dedent(source)), imports.copy(), {})
    except RecursionError:
        return set()
    return found
