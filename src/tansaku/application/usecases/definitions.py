"""関数が使う型・モデル・クラスの定義を、地図から引く（Issue #267）。LLM は使わない。

解説を頼むとき、関数の本文だけでは「何を受け取り、何を返すか」が具体的に書けない。
本文に出てくる名前を、そのモジュールから見える地図のクラスに結び、定義の本文を添える。

結ぶ決まり（決まった手順だけ。当て推量はしない）：
- 同じモジュールにあるクラスの名前
- モジュールが import したクラスの名前（`from .x import Order`）
- import したモジュールを通した名前（`from . import models` のあとの `models.Order`）
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass

from tansaku.application.usecases.architecture import module_of
from tansaku.domain.map import CodeMap, EdgeKind, EdgeStatus, Node, NodeKind

_NAME = re.compile(r"\b([A-Za-z_]\w*)(?:\.([A-Za-z_]\w*))?")


@dataclass(frozen=True)
class _Index:
    by_id: dict[str, Node]
    seen: dict[str, dict[str, str]]  # モジュール → 見える名前 → クラスの id
    via: dict[str, dict[str, str]]  # モジュール → import したモジュールの名前 → モジュールの id
    classes_in: dict[str, dict[str, str]]  # モジュール → クラスの名前 → id（上の段のクラスだけ）


_cache: dict[int, tuple[CodeMap, _Index]] = {}
_lock = threading.Lock()


def _index(code_map: CodeMap) -> _Index:
    with _lock:
        hit = _cache.get(id(code_map))
        if hit is not None and hit[0] is code_map:
            return hit[1]
    by_id = {n.id: n for n in code_map.nodes}
    classes_in: dict[str, dict[str, str]] = {}
    for n in code_map.nodes:
        parent = by_id.get(n.parent or "")
        if n.kind is NodeKind.CLASS and parent is not None and parent.kind is NodeKind.MODULE:
            classes_in.setdefault(parent.id, {})[n.name] = n.id
    seen = {m: dict(names) for m, names in classes_in.items()}
    via: dict[str, dict[str, str]] = {}
    for e in code_map.edges:
        if e.kind is not EdgeKind.IMPORTS or e.status is not EdgeStatus.RESOLVED:
            continue
        dst = by_id.get(e.dst or "")
        if dst is None:
            continue
        if dst.kind is NodeKind.CLASS:
            seen.setdefault(e.src, {}).setdefault(dst.name, dst.id)
        elif dst.kind is NodeKind.MODULE:
            via.setdefault(e.src, {})[dst.id.rsplit(".", 1)[-1]] = dst.id
    out = _Index(by_id, seen, via, classes_in)
    with _lock:
        _cache[id(code_map)] = (code_map, out)
        while len(_cache) > 8:
            _cache.pop(next(iter(_cache)))
    return out


def used_classes(code_map: CodeMap, node_id: str, source: str) -> list[str]:
    """関数の本文に出てくる名前のうち、地図のクラスに結べるもの（出てくる順・重ねない）。"""
    ix = _index(code_map)
    if node_id not in ix.by_id:
        return []
    mod = module_of(node_id, ix.by_id)
    seen = ix.seen.get(mod, {})
    via = ix.via.get(mod, {})
    out: list[str] = []
    for m in _NAME.finditer(source):
        head, attr = m.group(1), m.group(2)
        found = seen.get(head)
        if found is None and attr is not None and head in via:
            found = ix.classes_in.get(via[head], {}).get(attr)
        if found is not None and found != node_id and found not in out:
            out.append(found)
    return out


def class_span(code_map: CodeMap, class_id: str) -> tuple[str, int, int] | None:
    """クラスの（ファイル, 始めの行, 終わりの行）。"""
    n = _index(code_map).by_id.get(class_id)
    if n is None:
        return None
    return n.path, n.line_start, n.line_end
