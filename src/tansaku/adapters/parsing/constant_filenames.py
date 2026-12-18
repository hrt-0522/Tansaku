"""一つの関数の抜粋で、固定文字列だけから決まるファイル名を読む（ADR 0086）。"""

import re

from tree_sitter import Node

MAX_SOURCE = 8192
_MAX_NODES = 512
_MAX_DEPTH = 8
_MAX_LENGTH = 120
_FILENAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)+")


def _text(node: Node | None) -> str:
    return (node.text or b"").decode() if node else ""


def _value(node: Node | None, values: dict[str, str], depth: int = 0) -> str | None:
    """式全体が決まったときだけ返す。部分式を候補に登録しない。"""
    if node is None or depth > _MAX_DEPTH:
        return None
    if node.type == "identifier":
        return values.get(_text(node))
    if node.type == "parenthesized_expression" and node.named_child_count == 1:
        return _value(node.named_child(0), values, depth + 1)
    if node.type == "string_content":
        text = _text(node)
        return text if len(text) <= _MAX_LENGTH and re.fullmatch(r"[A-Za-z0-9_.-]+", text) else None
    if node.type == "interpolation" and node.child_count == 3:
        return _value(node.child_by_field_name("expression"), values, depth + 1)
    if node.type == "string" and _text(node.named_child(0)) in ('"', "'", 'f"', "f'"):
        parts = node.named_children[1:-1]
    elif (
        node.type == "concatenated_string"
        or node.type == "binary_operator"
        and _text(node.child_by_field_name("operator")) == "+"
    ):
        parts = node.named_children
    else:
        return None
    result = ""
    for part in parts:
        value = _value(part, values, depth + 1)
        if value is None or len(result) + len(value) > _MAX_LENGTH:
            return None
        result += value
    return result


def _filename_arg(node: Node) -> Node | None:
    """ファイル名の位置だけを見る。呼び出しの戻り値やパス全体は推測しない。"""
    if node.type == "binary_operator" and _text(node.child_by_field_name("operator")) == "/":
        return node.child_by_field_name("right")
    if node.type == "call" and _text(node.child_by_field_name("function")) in ("open", "Path"):
        args = node.child_by_field_name("arguments")
        return args.named_child(0) if args and args.named_child_count else None
    return None


def _fragment(part: Node) -> bool:
    """全文の部分一致でファイル名の断片が通らないよう、検索用の文だけを加工する。"""
    if part.type == "comment":
        return True
    if part.type != "string_content":
        return False
    text = _text(part)
    if "." not in text or "/" in text:
        return False
    literal = part.parent
    if literal is None or literal.parent is None:
        return False
    if _text(literal.named_child(0)).lower().startswith("f"):
        return True
    context = literal.parent
    if context.type == "argument_list" and context.parent:
        return _filename_arg(context.parent) == literal
    return context.type in (
        "assignment",
        "return_statement",
        "binary_operator",
        "concatenated_string",
        "parenthesized_expression",
    )


def filenames(node: Node, source: str) -> tuple[set[str], str]:
    body = node.child_by_field_name("body")
    if body is None:
        return set(), source
    safe = True
    # 動的な文字列や連結途中の断片を章全体の部分一致からも外す。引用原文は保つ。
    masked = bytearray(source.encode())
    pending = [node]
    count = 0
    while pending:
        part = pending.pop()
        count += 1
        if count + part.named_child_count + len(pending) > _MAX_NODES:
            return set(), source
        pending.extend(part.named_children)
        if part.type in ("global_statement", "nonlocal_statement", "named_expression"):
            safe = False
        if not _fragment(part):
            continue
        start, end = part.start_byte, part.end_byte
        masked[start:end] = masked[start:end].replace(b".", b" ")

    return (_collect(body) if safe else set()), masked.decode()


def _collect(body: Node) -> set[str]:
    # 文の順に既知の値だけを持ち、前方参照や循環をたどり直さない。
    values: dict[str, str] = {}
    found: set[str] = set()
    for stmt in body.named_children:
        if stmt.type == "comment":
            continue
        expr = stmt.named_child(0) if stmt.named_child_count else None
        if stmt.type == "with_statement" and expr:
            item = expr.named_child(0)
            expr = item.child_by_field_name("value") if item else None
            if expr and expr.type == "as_pattern":
                expr = expr.named_child(0)
        elif stmt.type not in ("return_statement", "expression_statement"):
            break
        if expr is None:
            break
        target = None
        if expr.type == "assignment":
            target = expr.child_by_field_name("left")
            expr = expr.child_by_field_name("right")
            if not target or not expr or expr.type == "assignment":
                break
        elif expr.type == "augmented_assignment":
            break
        arg = _filename_arg(expr)
        value = _value(arg or expr, values)
        if value and _FILENAME.fullmatch(value):
            found.add(value)
        if target:
            if target.type != "identifier":
                values.clear()
            elif value is not None and arg is None:
                values[_text(target)] = value
            else:
                values.pop(_text(target), None)
        if stmt.type != "expression_statement":
            break
    return found
