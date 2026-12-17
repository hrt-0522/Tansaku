"""巨大な章だけで使う、全件の呼出順と説明対象の近くの詳細（ADR 0076）。"""

from typing import Any

GUIDE = """この材料では章全体の順序は outline、steps はそのうちの詳細です。
outline の各行は [番号, 関数等のID, 深さ, 呼ぶ側のID, 状態, 種類, 呼ばれ方, 条件]。
ID と条件の数値はそれぞれ ids と conditions の添字（0 から）。null は情報なし。
全行をたどり、呼ぶ側・呼び先や前後の条件を踏まえて asked だけを説明してください。
章の導入・権限・流れを書く際は末尾までの経路、guards、出口の一覧（outcomes があれば番号と出口）も参照し、
詳細がない処理の中身や権限は推測で断定しないでください。"""


def outline(rows: list[dict[str, Any]]) -> dict[str, Any]:
    ids: dict[str, int] = {}
    conditions: dict[str, int] = {}
    order = []
    for row in rows:
        via = row["via"]
        label = row["branch"]["label"] if row.get("branch") else None
        order.append(
            [
                row["order"],
                ids.setdefault(row["node_id"], len(ids)),
                row["depth"],
                ids.setdefault(via, len(ids)) if via is not None else None,
                row["status"],
                row["kind"],
                row.get("edge"),
                conditions.setdefault(label, len(conditions)) if label is not None else None,
            ]
        )
    return {"ids": list(ids), "conditions": list(conditions), "outline": order}


def details(
    steps: list[dict[str, Any]], asked: list[int], guards: set[int]
) -> list[dict[str, Any]]:
    """直接の関係を優先し、入口から多数に分岐しても詳細が全件に戻らないようにする。"""
    picked = set(asked)
    targets = [s for s in steps if s["step"] in picked]
    callers = {s["via"] for s in targets}
    nodes = {s["id"] for s in targets}
    nearby = {n + d for n in asked for d in (-1, 1)}
    children = [s["step"] for s in steps if s["via"] in nodes]
    nearby.update(children[:12] + children[-12:])
    nearby.update(guards)
    return [
        s
        for s in steps
        if s["step"] in picked or s["step"] in nearby or s["id"] in callers or s["depth"] == 0
    ]


def share_prefixes(order: dict[str, Any]) -> dict[str, Any]:
    """同じ完全修飾名の前半だけを共有する。短縮名が衝突しても元の名前を復元できる。"""
    prefixes: dict[str, int] = {}
    names = []
    savings = 0
    for node in order["ids"]:
        module, dot, name = node.rpartition(".")
        prefix = module + dot
        index = prefixes.setdefault(prefix, len(prefixes))
        names.append([index, name])
        savings += len(prefix.encode()) - len(str(index)) - 3
    if savings <= sum(len(p.encode()) + 3 for p in prefixes) + 128:
        return order
    return {**order, "ids": names, "prefixes": list(prefixes)}
