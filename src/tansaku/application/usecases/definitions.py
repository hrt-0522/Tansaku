"""関数が使う型・モデル・クラスの定義を、地図から引く（Issue #267）。LLM は使わない。

解説を頼むとき、関数の本文だけでは「何を受け取り、何を返すか」が具体的に書けない。
本文に出てくる名前を、そのモジュールから見える地図のクラスに結び、定義の本文を添える。

結ぶ決まり（決まった手順だけ。当て推量はしない）：
- 同じモジュールにあるクラスの名前
- モジュールが import したクラスの名前（`from .x import Order`）
- import したモジュールを通した名前（`from . import models` のあとの `models.Order`）
- 結んだクラスの親クラス（`class X(A, B)`）も、地図にある所までたどる（Issue #270）
- import した名前が地図の点でなく、モジュールの上の段の代入（型の別名など）なら、その文を渡す
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable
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
    names_from: dict[str, dict[str, str]]  # モジュール → import した名前 → その名前があるモジュール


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
    names_from: dict[str, dict[str, str]] = {}
    for e in code_map.edges:
        if e.kind is not EdgeKind.IMPORTS or e.status is not EdgeStatus.RESOLVED:
            continue
        dst = by_id.get(e.dst or "")
        if dst is None:
            continue
        if dst.kind is NodeKind.CLASS:
            seen.setdefault(e.src, {}).setdefault(dst.name, dst.id)
        elif dst.kind is NodeKind.MODULE:
            last = dst.id.rsplit(".", 1)[-1]
            name = (e.raw or "").rsplit(".", 1)[-1]
            if e.raw and e.raw.endswith("." + name) and name != last and name.isidentifier():
                # `from m import Name` の Name が地図の点でない（型の別名・定数など）
                names_from.setdefault(e.src, {})[name] = dst.id
            else:
                via.setdefault(e.src, {})[last] = dst.id
    out = _Index(by_id, seen, via, classes_in, names_from)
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


Reader = Callable[[str], str]
MAX_BASE_DEPTH = 3
ALIAS_LINES = 8
_CLASS_HEAD = re.compile(r"class\s+\w+\s*\(([^)]*)\)")


def bases_of(code_map: CodeMap, class_id: str, read: Reader) -> list[str]:
    """クラスの親クラスのうち地図にあるもの（近い順・重ねない。MAX_BASE_DEPTH 段まで）。"""
    ix = _index(code_map)
    out: list[str] = []
    level = [class_id]
    for _ in range(MAX_BASE_DEPTH):
        nxt: list[str] = []
        for cid in level:
            n = ix.by_id.get(cid)
            if n is None:
                continue
            try:
                lines = read(n.path).splitlines()
            except (OSError, KeyError):
                continue
            head = " ".join(lines[n.line_start - 1 : n.line_start + 4])
            m = _CLASS_HEAD.search(head)
            if m is None:
                continue
            for b in used_classes(code_map, cid, m.group(1)):
                if b != class_id and b not in out:
                    out.append(b)
                    nxt.append(b)
        level = nxt
    return out


def used_aliases(
    code_map: CodeMap, node_id: str, source: str, read: Reader
) -> list[tuple[str, str]]:
    """関数の本文に出てくる、import した型の別名など（id, 代入の文に行番号を付けたもの）。"""
    ix = _index(code_map)
    if node_id not in ix.by_id:
        return []
    names = ix.names_from.get(module_of(node_id, ix.by_id), {})
    out: list[tuple[str, str]] = []
    done: set[str] = set()
    for m in _NAME.finditer(source):
        name = m.group(1)
        mod = names.get(name)
        if mod is None or name in done:
            continue
        done.add(name)
        text = _assignment(ix.by_id[mod].path if mod in ix.by_id else "", name, read)
        if text is not None:
            out.append((f"{mod}.{name}", text))
    return out


def _assignment(path: str, name: str, read: Reader) -> str | None:
    """モジュールの上の段の `name = ...`（`name: X = ...`）の文。括弧が閉じるまで。"""
    try:
        lines = read(path).splitlines()
    except (OSError, KeyError):
        return None
    head = re.compile(rf"^{re.escape(name)}\s*(?::[^=]*)?=")
    for i, line in enumerate(lines):
        if not head.match(line):
            continue
        depth = 0
        out = []
        for j in range(i, min(len(lines), i + ALIAS_LINES)):
            out.append(f"{j + 1}|{lines[j]}")
            depth += sum(lines[j].count(c) for c in "([{") - sum(lines[j].count(c) for c in ")]}")
            if depth <= 0 and not lines[j].rstrip().endswith("\\"):
                break
        return "\n".join(out)
    return None
