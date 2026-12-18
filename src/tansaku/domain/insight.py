"""LLM の解説（設計読み役 Architect の出力）と、それを地図と照らす決まり（ADR 0044）。

- 形・長さ・言葉（日本語）をプログラムが確かめる。外れたものは通さず、問題として返す
- 名前（大事な定義・読み始める点）は地図にあるものだけ残す。無いものは落として数える
- 文の中の `名前` は地図（点・ファイル・外のつながりの名前）にあるものだけ。無ければやり直させ、
  最後の回は印（unverified）を付けて残す
- どの解説にも AI の印（origin="llm"）を付けて外に出す
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from tansaku.domain.map import CodeMap, NodeKind

PROMPT_VERSION = "architect-2"  # 頼み方（決まり・形・材料）を変えたら上げる。上げると作り直す
# 全体像と機能の名前の頼み方だけを変えたら上げる（モジュールの解説は作り直さない）
OVERVIEW_VERSION = "overview-2"
FEATURE_SUFFIX = "機能"  # 機能の名前は「ログイン機能」のように、機能要件の言葉で

MAX_ROLE = 80
MAX_DETAIL = 700
MAX_PURPOSE = 500
MAX_HOW = 800
MAX_NAME = 30
MAX_SUMMARY = 200
MAX_KEY_DEFS = 5
MAX_START_AT = 5

# アーキテクチャの層（application.usecases.architecture.LAYERS と同じ。テストで揃っているか確かめる）
LAYER_IDS: tuple[str, ...] = ("api", "deps", "service", "model", "infra", "migration", "test")

_JA = re.compile(r"[぀-ヿ一-鿿]")
_TERM = re.compile(r"`([^`\n]{1,120})`")


@dataclass(frozen=True)
class ModuleInsight:
    module: str
    role: str  # 一行の役目
    detail: str  # 初めての人向けの説明
    layer: str | None  # プログラムが分けられなかったときだけ
    key_defs: tuple[str, ...]
    unverified: tuple[str, ...] = ()  # 文の中の、地図で確かめられなかった名前


@dataclass(frozen=True)
class Overview:
    purpose: str
    how_to_read: str
    start_at: tuple[str, ...]
    unverified: tuple[str, ...] = ()


@dataclass(frozen=True)
class FeatureInsight:
    feature: str
    name: str
    summary: str
    unverified: tuple[str, ...] = ()


@dataclass
class CheckedModules:
    items: list[ModuleInsight] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)  # 頼み直すモジュール
    dropped: int = 0


@dataclass
class CheckedOverview:
    overview: Overview | None = None
    features: list[FeatureInsight] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    dropped: int = 0


def known_names(code_map: CodeMap) -> set[str]:
    """文の中に書いてよい名前：点の id と名前・ファイル・外のつながりの名前（とその末尾）。"""
    out: set[str] = set()
    for n in code_map.nodes:
        out.update({n.id, n.name, n.path})
        parts = n.id.split(".")
        for i in range(len(parts)):
            out.add(".".join(parts[i:]))
        folder = n.path.rsplit("/", 1)[0] if "/" in n.path else ""
        while folder:
            out.update({folder, folder + "/"})
            folder = folder.rsplit("/", 1)[0] if "/" in folder else ""
    for e in code_map.edges:
        for name in (e.target, e.raw):
            if name:
                out.add(name)
                out.add(name.split(".")[-1])
                out.add(name.split(".")[0])
    for ep in code_map.entry_points:
        if ep.path:
            out.add(ep.path)
            if ep.method:
                out.add(f"{ep.method} {ep.path}")
    return out


def _norm(term: str) -> str:
    t = term.strip()
    t = re.sub(r"\(.*\)$", "", t)  # 呼び出しの形 f() や f(x)
    return t.strip()


_NAME_SHAPE = re.compile(r"[A-Za-z_][\w.]*")


def _path_known(t: str, known: set[str]) -> bool:
    return any(k.startswith("/") and k.startswith(t.rstrip("/")) for k in known)


def unknown_terms(
    text: str,
    known: set[str],
    *,
    local_underscore: bool | None = None,
    local_headers: set[str] | None = None,
    local_filenames: set[str] | None = None,
) -> list[str]:
    """文の中の `名前` で、地図に無いもの（並びは出た順、重なりなし）。

    名前の形でないもの（記号・書き方の例）は確かめない。URL のパスは、入口のパスの頭と合えばよい（Issue #196）。
    """
    out: list[str] = []
    for raw in _TERM.findall(text):
        # 呼び出しの括弧を外す前に、単独の下線だけをステップ内の束縛で判定する。
        if raw.strip() == "_" and local_underscore is not None:
            if not local_underscore and "_" not in out:
                out.append("_")
            continue
        # 呼び出しや識別子全体には広げず、同じ関数で確認したキーだけを扱う。
        term = raw.strip()
        if local_filenames and term in local_filenames:
            continue
        if local_headers and term.isascii() and term.lower() in local_headers:
            continue
        t = _norm(raw)
        if not t or t in known or t.rstrip("/") in known:
            continue
        if t.startswith("/"):
            if _path_known(t, known):
                continue
        elif not _NAME_SHAPE.fullmatch(t):
            header = local_headers is not None and re.fullmatch(
                r"[A-Za-z][A-Za-z0-9_]*(?:-[A-Za-z0-9_]+)+", term
            )
            filename = local_filenames is not None and re.fullmatch(
                r"[A-Za-z_][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)+", term
            )
            if not header and not filename:
                continue
        if t not in out:
            out.append(t)
    return out


def _text(raw: dict[str, Any], key: str, limit: int, where: str, problems: list[str]) -> str | None:
    v = raw.get(key)
    if not isinstance(v, str) or not v.strip():
        problems.append(f"{where}：{key} が空")
        return None
    v = v.strip()
    if len(v) > limit:
        problems.append(f"{where}：{key} が長すぎる（{len(v)} 字。{limit} 字まで）")
        return None
    if not _JA.search(v):
        problems.append(f"{where}：{key} は日本語で書く")
        return None
    return v


def _ids(raw: Any) -> list[str]:
    return [x for x in raw if isinstance(x, str)] if isinstance(raw, list) else []


def check_modules(
    raw: Any,
    asked: Sequence[str],
    code_map: CodeMap,
    *,
    may_layer: set[str],
    final: bool,
    known: set[str] | None = None,
) -> CheckedModules:
    """モジュールの解説を照らす。may_layer はプログラムが層を分けられなかったモジュール。"""
    got = CheckedModules()
    known = known if known is not None else known_names(code_map)
    by_id = {n.id: n for n in code_map.nodes}
    items = raw.get("modules") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        got.problems.append("答えの形が違う：modules の並びが要る")
        got.failed = list(asked)
        return got
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            got.problems.append("答えの形が違う：modules の中身は object")
            continue
        mod = item.get("module")
        if not isinstance(mod, str) or mod not in asked:
            got.problems.append(f"頼んでいないモジュール：{mod}")
            continue
        if mod in seen:
            got.problems.append(f"同じモジュールが 2 回ある：{mod}")
            continue
        seen.add(mod)
        problems: list[str] = []
        role = _text(item, "role", MAX_ROLE, mod, problems)
        detail = _text(item, "detail", MAX_DETAIL, mod, problems)
        layer = item.get("layer")
        if layer is not None and layer not in LAYER_IDS:
            problems.append(f"{mod}：知らない層 {layer}（{'・'.join(LAYER_IDS)} か null）")
        if mod not in may_layer:
            layer = None
        defs: list[str] = []
        for d in _ids(item.get("key_defs")):
            n = by_id.get(d)
            inside = n is not None and n.kind is not NodeKind.MODULE and _module_of(d, by_id) == mod
            if inside and d not in defs and len(defs) < MAX_KEY_DEFS:
                defs.append(d)
            else:
                got.dropped += 1
        unknown = unknown_terms(f"{role or ''}\n{detail or ''}", known)
        if unknown and not final:
            problems.append(f"{mod}：地図に無い名前を書いている：{'・'.join(unknown)}")
        if problems or role is None or detail is None:
            got.problems += problems
            got.failed.append(mod)
            continue
        got.items.append(
            ModuleInsight(
                mod,
                role,
                detail,
                layer if isinstance(layer, str) else None,
                tuple(defs),
                tuple(unknown),
            )
        )
    for mod in asked:
        if mod not in seen:
            got.problems.append(f"答えの無いモジュール：{mod}")
            got.failed.append(mod)
    return got


def check_overview(
    raw: Any,
    code_map: CodeMap,
    feature_ids: Sequence[str],
    *,
    final: bool,
    known: set[str] | None = None,
) -> CheckedOverview:
    """全体像と機能の名前を照らす。"""
    got = CheckedOverview()
    known = known if known is not None else known_names(code_map)
    ids = {n.id for n in code_map.nodes}
    ov = raw.get("overview") if isinstance(raw, dict) else None
    if not isinstance(ov, dict):
        got.problems.append("答えの形が違う：overview が要る")
    else:
        problems: list[str] = []
        purpose = _text(ov, "purpose", MAX_PURPOSE, "overview", problems)
        how = _text(ov, "how_to_read", MAX_HOW, "overview", problems)
        start: list[str] = []
        for s in _ids(ov.get("start_at")):
            if s in ids and s not in start and len(start) < MAX_START_AT:
                start.append(s)
            else:
                got.dropped += 1
        unknown = unknown_terms(f"{purpose or ''}\n{how or ''}", known)
        if unknown and not final:
            problems.append(f"overview：地図に無い名前を書いている：{'・'.join(unknown)}")
        if problems or purpose is None or how is None:
            got.problems += problems
        else:
            got.overview = Overview(purpose, how, tuple(start), tuple(unknown))
    feats = raw.get("features") if isinstance(raw, dict) else None
    seen: set[str] = set()
    for f in feats if isinstance(feats, list) else []:
        if not isinstance(f, dict):
            continue
        fid = f.get("feature")
        if not isinstance(fid, str) or fid not in feature_ids or fid in seen:
            got.dropped += 1
            continue
        problems = []
        name = _text(f, "name", MAX_NAME, fid, problems)
        if name is not None and not name.endswith(FEATURE_SUFFIX):
            problems.append(
                f"{fid}：機能の名前は「〜{FEATURE_SUFFIX}」で終える（例：ログイン{FEATURE_SUFFIX}）"
            )
            name = None
        summary = _text(f, "summary", MAX_SUMMARY, fid, problems)
        unknown = unknown_terms(f"{name or ''}\n{summary or ''}", known)
        if unknown and not final:
            problems.append(f"{fid}：地図に無い名前を書いている：{'・'.join(unknown)}")
        if problems or name is None or summary is None:
            got.problems += problems
            continue
        seen.add(fid)
        got.features.append(FeatureInsight(fid, name, summary, tuple(unknown)))
    missing = [f for f in feature_ids if f not in seen]
    if missing and not final:
        got.problems.append(f"名前の無い機能：{'・'.join(missing)}")
    return got


def _module_of(node_id: str, by_id: dict[str, Any]) -> str:
    n = by_id.get(node_id)
    while n is not None and n.kind is not NodeKind.MODULE and n.parent:
        n = by_id.get(n.parent)
    return n.id if n is not None else node_id


def module_digests(code_map: CodeMap, extras: dict[str, str]) -> dict[str, str]:
    """モジュールの指紋：中の点・出るつながり・extra（頼み方のバージョン・ソースの指紋など）から決まる。

    extras のモジュールだけを、地図を 1 回なめて出す。
    """
    by_id = {n.id: n for n in code_map.nodes}
    owner = {n.id: _module_of(n.id, by_id) for n in code_map.nodes}
    inside: dict[str, list[tuple[str, str, int, int]]] = {m: [] for m in extras}
    for n in code_map.nodes:
        m = owner[n.id]
        if m in inside:
            inside[m].append((n.id, str(n.kind), n.line_start, n.line_end))
    out: dict[str, list[tuple[str, str, str, str, str]]] = {m: [] for m in extras}
    for e in code_map.edges:
        src_mod = owner.get(e.src)
        if src_mod is not None and src_mod in out:
            out[src_mod].append((e.src, e.dst or "", str(e.kind), str(e.status), e.target or ""))
    return {
        m: hashlib.sha256(repr((m, sorted(inside[m]), sorted(out[m]), extra)).encode()).hexdigest()[
            :32
        ]
        for m, extra in extras.items()
    }


def module_digest(code_map: CodeMap, module_id: str, extra: str = "") -> str:
    return module_digests(code_map, {module_id: extra})[module_id]


def digest_of(parts: Iterable[str]) -> str:
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()[:32]


def module_json(m: ModuleInsight) -> dict[str, Any]:
    return {
        "module": m.module,
        "role": m.role,
        "detail": m.detail,
        "layer": m.layer,
        "key_defs": list(m.key_defs),
        "unverified": list(m.unverified),
        "origin": "llm",
    }


def module_from_json(d: dict[str, Any]) -> ModuleInsight:
    return ModuleInsight(
        d["module"],
        d["role"],
        d["detail"],
        d.get("layer"),
        tuple(d.get("key_defs", ())),
        tuple(d.get("unverified", ())),
    )


def overview_json(o: Overview) -> dict[str, Any]:
    return {
        "purpose": o.purpose,
        "how_to_read": o.how_to_read,
        "start_at": list(o.start_at),
        "unverified": list(o.unverified),
        "origin": "llm",
    }


def feature_json(f: FeatureInsight) -> dict[str, Any]:
    return {
        "feature": f.feature,
        "name": f.name,
        "summary": f.summary,
        "unverified": list(f.unverified),
        "origin": "llm",
    }


def stability(a: dict[str, ModuleInsight], b: dict[str, ModuleInsight]) -> dict[str, Any]:
    """同じ地図で 2 回作った解説が、どれだけ揃うか（評価のため）。"""
    both = sorted(set(a) & set(b))
    only = len(set(a) ^ set(b))
    layered = [m for m in both if a[m].layer is not None or b[m].layer is not None]
    agree = sum(1 for m in layered if a[m].layer == b[m].layer)
    jac = []
    for m in both:
        x, y = set(a[m].key_defs), set(b[m].key_defs)
        jac.append(1.0 if not (x | y) else len(x & y) / len(x | y))
    return {
        "both": len(both),
        "only_one": only,
        "layer_agree": agree / len(layered) if layered else 1.0,
        "key_defs_jaccard": sum(jac) / len(jac) if jac else 1.0,
    }
