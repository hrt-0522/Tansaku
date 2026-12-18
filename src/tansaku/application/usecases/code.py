"""エディターの見方（Issue #105）で使う事実。どれも地図から決まった手順で作る。

- ファイルの一覧：ファイルの木から開くため
- ファイルの定義と呼び出し：ソースの中の名前を押して定義へ飛ぶため（行ごとの行き先）
- 点の呼ぶ元と呼ぶ先：開いている関数を、どこから呼ばれ、何を呼ぶか
- 結べない呼び出し：上の帯から開く一覧。理由を言葉にする
- 関数・クラスの中身（Issue #131、ADR 0048）：引数・中の変数・メソッド・属性。読む役がその場で取り出す
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
from typing import Any

from tansaku.application.ports import ScopeReader
from tansaku.application.usecases.architecture import LAYERS, module_layers, module_of
from tansaku.application.usecases.roadmap import is_aside_module
from tansaku.domain.map import CodeMap, EdgeKind, EdgeStatus, NodeKind
from tansaku.languages.python.scope import ClassScope, FunctionScope

_CALL_KINDS = frozenset({EdgeKind.CALLS, EdgeKind.DEPENDS})

# 結べない理由（言語の読む役が付ける名前）→ 初めての人向けの説明。知らない理由はそのまま出す
EXPLAIN = {
    "rust_macro": "マクロを展開しないため、呼び出し先を決められません",
    "syntax_error": "ファイルの構文を解析できなかったため、このファイルの定義と呼び出しを省きました",
    "attribute": "オブジェクトの属性を通した呼び出しで、そのオブジェクトの型が分からなかった（例：self.db.save の db の型が書かれていない）",
    "annotation": "型の注釈に書いた型が、このリポジトリに見つからなかった",
    "call_result": "関数を呼んだ結果に対する呼び出しで、その関数が何を返すかが分からなかった",
    "depth": "たどる深さの上限に届いたので、それより先を決めなかった",
    "dict_dispatch": "辞書から関数を選んで呼んでいる（動的な呼び出し）。候補は辞書の中身から挙げた",
    "expression": "式の結果を呼んでいて、行き先が分からなかった",
    "getattr": "getattr で名前を組み立てて呼んでいる（動的な呼び出し）。候補は名前の頭から挙げた",
    "loop_variable": "for の変数を通した呼び出しで、その変数の型が分からなかった",
    "missing_module": "import しているモジュールが、このリポジトリにも外のライブラリにも見つからなかった",
    "missing_symbol": "import した名前が、そのモジュールの中に見つからなかった",
    "parameter": "引数を通した呼び出しで、その引数の型が書かれていなかった",
    "return_value": "戻り値に対する呼び出しで、戻り値の型が分からなかった",
    "subscript": "リストや辞書の要素を呼んでいて、要素の型が分からなかった",
    "unknown_name": "この名前がどこで定義されたかを見つけられなかった",
    "inherited": "親クラスから受け継いだメソッドの候補",
    "super": "super() を通した呼び出しの候補",
}


class NotInMap(KeyError):
    """地図に無いファイル。"""


def _by_id(code_map: CodeMap) -> dict[str, Any]:
    return {n.id: n for n in code_map.nodes}


def files(code_map: CodeMap) -> list[dict[str, Any]]:
    """地図のファイル（モジュール）。場所の順。"""
    by_id = _by_id(code_map)
    funcs: dict[str, int] = {}
    classes: dict[str, int] = {}
    for n in code_map.nodes:
        if n.kind in (NodeKind.FUNCTION, NodeKind.CLASS):
            mod = module_of(n.id, by_id)
            target = funcs if n.kind is NodeKind.FUNCTION else classes
            target[mod] = target.get(mod, 0) + 1
    return sorted(
        (
            {
                "path": n.path,
                "module": n.id,
                "functions": funcs.get(n.id, 0),
                "classes": classes.get(n.id, 0),
                "aside": is_aside_module(n.id, n.path),
            }
            for n in code_map.nodes
            if n.kind is NodeKind.MODULE
        ),
        key=lambda f: f["path"],
    )


def _call(e: Any, by_id: dict[str, Any]) -> dict[str, Any]:
    dst = by_id.get(e.dst) if e.dst else None
    return {
        "line": e.line,
        "src": e.src,
        "raw": e.raw,
        "dst": e.dst,
        "status": str(e.status),
        "reason": e.reason,
        "kind": str(e.kind),
        "target": e.target,
        "origin": str(e.origin),
        "dst_file": dst.path if dst else None,
        "dst_line": dst.line_start if dst else None,
    }


def outline(code_map: CodeMap, file: str) -> dict[str, Any]:
    """ファイルの定義と、行ごとの呼び出し（行き先つき）。地図に無ければ NotInMap。"""
    by_id = _by_id(code_map)
    mod = next((n for n in code_map.nodes if n.kind is NodeKind.MODULE and n.path == file), None)
    if mod is None:
        raise NotInMap(file)
    in_file = {n.id for n in code_map.nodes if n.path == file}
    defs = [
        {
            "id": n.id,
            "kind": str(n.kind),
            "name": n.name,
            "line": n.line_start,
            "line_end": n.line_end,
            "parent": n.parent,
        }
        for n in sorted(code_map.nodes, key=lambda x: (x.line_start, x.id))
        if n.path == file and n.kind in (NodeKind.FUNCTION, NodeKind.CLASS)
    ]
    calls = [
        _call(e, by_id)
        for e in sorted(code_map.edges, key=lambda e: (e.line, e.src))
        if e.src in in_file and e.kind in _CALL_KINDS
    ]
    return {"file": file, "module": mod.id, "defs": defs, "calls": calls}


def links(code_map: CodeMap, node_id: str) -> dict[str, Any]:
    """点の呼ぶ元（呼んでいる場所つき）と呼ぶ先（呼ぶ順）。地図に無ければ KeyError。"""
    by_id = _by_id(code_map)
    node = by_id.get(node_id)
    if node is None:
        raise KeyError(node_id)
    callers = []
    callees = []
    for e in code_map.edges:
        if e.kind not in _CALL_KINDS:
            continue
        if e.dst == node_id and e.src != node_id:
            src = by_id.get(e.src)
            callers.append(
                {
                    "src": e.src,
                    "name": src.name if src else e.src,
                    "file": src.path if src else "",
                    "line": e.line,
                    "status": str(e.status),
                }
            )
        if e.src == node_id:
            callees.append(_call(e, by_id))
    callers.sort(key=lambda c: (c["file"], c["line"]))
    callees.sort(key=lambda c: (c["line"], c["raw"] or ""))
    return {
        "node": {
            "id": node.id,
            "kind": str(node.kind),
            "name": node.name,
            "file": node.path,
            "line": node.line_start,
            "line_end": node.line_end,
            "module": module_of(node.id, by_id),
        },
        "callers": callers,
        "callees": callees,
    }


def unresolved(code_map: CodeMap, *, offset: int = 0, limit: int | None = None) -> dict[str, Any]:
    """結べない呼び出し（行き先を決められなかったもの）。理由の説明と場所つき。"""
    by_id = _by_id(code_map)
    items = []
    for e in sorted(code_map.edges, key=lambda e: (e.src, e.line)):
        if (
            e.kind is not EdgeKind.CALLS and e.reason != "syntax_error"
        ) or e.status is not EdgeStatus.UNRESOLVED:
            continue
        src = by_id.get(e.src)
        items.append(
            {
                "src": e.src,
                "raw": e.raw,
                "reason": e.reason,
                "explain": EXPLAIN.get(e.reason or "", e.reason or "理由の記録が無い"),
                "file": src.path if src else "",
                "line": e.line,
            }
        )
    end = None if limit is None else offset + limit
    return {"total": len(items), "offset": offset, "limit": limit, "items": items[offset:end]}


EXAMPLES = 5


SHARED_LAYERS = frozenset({"model"})  # データの形はどの層からも使ってよい


def direction(src_rank: int | None, dst_rank: int | None, dst_layer: str | None = None) -> str:
    """層の順位（小さいほど上）から、つながりの向きを決める。

    down：上から 1〜2 段下へ（ふつうの向き）。skip：3 段以上飛ばして下へ（受け口から基盤へ直接など）。
    reverse：下から上へ（逆向き）。side：同じ段どうし。free：向きを見ない層（移行・まだ分けていない）。
    モデル（データの形）へ下りるつながりは、段を飛ばしても down とする。
    """
    if src_rank is None or dst_rank is None:
        return "free"
    if src_rank > dst_rank:
        return "reverse"
    if src_rank == dst_rank:
        return "side"
    if dst_layer in SHARED_LAYERS:
        return "down"
    return "skip" if dst_rank - src_rank >= 3 else "down"


def layer_graph(code_map: CodeMap) -> dict[str, Any]:
    """層どうしのつながり（プログラムが結んだ呼び出し・依存・参照の数）と向き。テスト・見本は除く。"""
    by_id = _by_id(code_map)
    layer_of = module_layers(code_map)
    rank = {lid: r for lid, _, _, r in LAYERS}
    counts: dict[tuple[str, str], int] = {}
    examples: dict[tuple[str, str], list[dict[str, Any]]] = {}
    modules: dict[str, int] = {}
    aside = {
        n.id for n in code_map.nodes if n.kind is NodeKind.MODULE and is_aside_module(n.id, n.path)
    }
    for mod, ly in layer_of.items():
        if mod not in aside and ly != "test":
            modules[ly] = modules.get(ly, 0) + 1
    for e in code_map.edges:
        if (
            e.kind not in (EdgeKind.CALLS, EdgeKind.DEPENDS, EdgeKind.REFERENCES)
            or e.status is not EdgeStatus.RESOLVED
            or str(e.origin) != "program"
            or e.dst is None
            or e.dst not in by_id
        ):
            continue
        sm, dm = module_of(e.src, by_id), module_of(e.dst, by_id)
        if sm in aside or dm in aside:
            continue
        sl, dl = layer_of.get(sm, "unclassified"), layer_of.get(dm, "unclassified")
        if sl == dl or "test" in (sl, dl):
            continue
        key = (sl, dl)
        counts[key] = counts.get(key, 0) + 1
        ex = examples.setdefault(key, [])
        if len(ex) < EXAMPLES:
            src = by_id.get(e.src)
            ex.append({"src": e.src, "dst": e.dst, "file": src.path if src else "", "line": e.line})
    return {
        "layers": [
            {"id": lid, "title": title, "role": role, "rank": r, "modules": modules.get(lid, 0)}
            for lid, title, role, r in LAYERS
            if modules.get(lid, 0) > 0
        ],
        "edges": [
            {
                "src": s,
                "dst": d,
                "count": n,
                "direction": direction(rank.get(s), rank.get(d), d),
                "examples": examples[(s, d)],
            }
            for (s, d), n in sorted(counts.items(), key=lambda x: (-x[1], x[0]))
        ],
    }


def inside(
    code_map: CodeMap, node_id: str, read: Callable[[str], str], reader: ScopeReader
) -> dict[str, Any]:
    """関数・クラスの中身。地図に無い点は KeyError。ソースが読めなければ中身は空にする。"""
    by_id = _by_id(code_map)
    node = by_id.get(node_id)
    if node is None or node.kind not in (NodeKind.FUNCTION, NodeKind.CLASS):
        raise KeyError(node_id)
    text = read(node.path)
    head = {
        "id": node.id,
        "kind": str(node.kind),
        "name": node.name,
        "file": node.path,
        "line": node.line_start,
        "line_end": node.line_end,
    }
    scope = reader.inside(text, node.line_start, node.line_end, path=node.path, name=node.name)
    children = sorted(
        (n for n in code_map.nodes if n.parent == node.id and n.kind is NodeKind.FUNCTION),
        key=lambda n: (n.name != "__init__", n.line_start, n.id),
    )
    if isinstance(scope, ClassScope):
        methods = []
        for m in children:
            ms = reader.inside(text, m.line_start, m.line_end, path=m.path, name=m.name)
            ps = ms.params if isinstance(ms, FunctionScope) else []
            if (
                node.path.endswith(".py")
                and ps
                and ps[0].kind == "param"
                and not _is_static(m.id, code_map)
            ):
                ps = ps[1:]  # self・cls は出さない
            params = [_STAR.get(p.kind, "") + p.name for p in ps]
            methods.append(
                {
                    "id": m.id,
                    "name": m.name,
                    "line": m.line_start,
                    "line_end": m.line_end,
                    "params": params,
                }
            )
        return {
            "kind": "class",
            "node": head,
            "bases": scope.bases,
            "methods": methods,
            "class_vars": [asdict(v) for v in scope.class_vars],
            "attrs": [asdict(a) for a in scope.attrs],
        }
    if isinstance(scope, FunctionScope):
        owner = by_id.get(node.parent or "")
        if _is_static(node.id, code_map):
            owner = None  # 最初の引数は self ではない
        siblings = (
            {n.name: n.id for n in code_map.nodes if n.parent == owner.id}
            if owner is not None and owner.kind is NodeKind.CLASS
            else {}
        )
        inner = {n.name: n.id for n in children}
        locals_ = []
        for v in scope.locals:
            d = asdict(v)
            d["node"] = inner.get(v.name) if v.kind == "def" else None
            locals_.append(d)
        return {
            "kind": "function",
            "node": head,
            "owner": owner.id if owner is not None and owner.kind is NodeKind.CLASS else None,
            "params": [asdict(p) for p in scope.params],
            "locals": locals_,
            "attrs": [asdict(a) | {"method": siblings.get(a.name)} for a in scope.attrs],
            "returns": scope.returns,
        }
    return {"kind": str(node.kind), "node": head, "missing": True}


_STAR = {"*args": "*", "**kwargs": "**"}


def _is_static(node_id: str, code_map: CodeMap) -> bool:
    """@staticmethod の付いたメソッド。最初の引数も、ふつうの引数として出す。"""
    return any(
        e.src == node_id
        and e.kind is EdgeKind.DECORATED_BY
        and (e.raw or "").endswith("staticmethod")
        for e in code_map.edges
    )
