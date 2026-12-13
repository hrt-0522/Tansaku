"""設計読み役のユースケース（LLM を使わない分）：機能の一覧と層の分け方。

- 機能：入口を、入口のあるモジュールでまとめる（FR-FT-03・ADR 0037）。どの入口もちょうど 1 つの
  機能に入る（FR-FT-02）。名前はモジュールの名前。LLM の名付けは後で足し、印を付ける
- 層：外からの入口（テストと移行を除く）を持つモジュールは API。ほかはモジュールの名前の部分から、
  決まりで分ける（FR-AR-01）。決まりで分けられないものは
  「まだ分けていない」に入れる（LLM で分けるのは後）。層の向きに逆らう呼び出しを数える
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from tansaku.application.usecases.flow import FLOW_KINDS
from tansaku.domain.map import CodeMap, EdgeKind, EdgeStatus, Node, NodeKind, Origin
from tansaku.domain.reach import reach

UNCLASSIFIED = "unclassified"

# 層：id・名前・役目・向きの順位（小さいほど上。上から下へ呼ぶのが正しい向き。None は向きを見ない）
LAYERS: tuple[tuple[str, str, str, int | None], ...] = (
    ("api", "API（受け口）", "外からの呼び出しを受けて、検査し、処理を呼ぶ", 0),
    ("deps", "依存の注入", "受け口に DB のセッションやログイン中の利用者などを渡す", 1),
    ("service", "処理", "仕事の手順をまとめ、置き場を読み書きする", 2),
    ("model", "モデル", "データの形（テーブル・入出力の形）を決める", 3),
    ("infra", "基盤", "設定・DB の接続・暗号・外とのやりとりなどの土台", 3),
    ("migration", "DB の移行", "テーブルの形を変える手順", None),
    ("test", "テスト", "振る舞いを確かめる。使い方の見本にもなる", None),
    (UNCLASSIFIED, "まだ分けていない", "名前の決まりでは分けられなかったもの", None),
)

_PARTS: tuple[tuple[str, frozenset[str]], ...] = (
    ("deps", frozenset({"deps", "dependencies"})),
    (
        "api",
        frozenset(
            {
                "api",
                "routes",
                "routers",
                "router",
                "views",
                "endpoints",
                "controllers",
                "handlers",
                "cli",
                "commands",
            }
        ),
    ),
    ("model", frozenset({"models", "model", "schemas", "schema", "entities", "domain"})),
    (
        "service",
        frozenset(
            {
                "crud",
                "services",
                "service",
                "usecases",
                "use_cases",
                "repositories",
                "repository",
                "repo",
                "repos",
            }
        ),
    ),
    (
        "infra",
        frozenset(
            {
                "core",
                "config",
                "settings",
                "db",
                "database",
                "security",
                "infra",
                "infrastructure",
                "adapters",
                "utils",
                "util",
            }
        ),
    ),
)
_ENTRY_NOT_API = frozenset({"pytest", "alembic"})
_EDGE_KINDS = frozenset({EdgeKind.CALLS, EdgeKind.DEPENDS, EdgeKind.REFERENCES})


def classify_module(module: str) -> str:
    """モジュールの名前から層を決める。後ろの部分ほど強い（app.api.deps は依存の注入）。"""
    parts = module.split(".")
    last = parts[-1]
    if (
        any(p in {"tests", "test"} for p in parts)
        or last.startswith("test_")
        or last.endswith("_test")
        or last == "conftest"
    ):
        return "test"
    if any(p in {"alembic", "migrations"} for p in parts):
        return "migration"
    for part in reversed(parts):
        for layer, names in _PARTS:
            if part in names:
                return layer
    return UNCLASSIFIED


@dataclass(frozen=True)
class Feature:
    id: str
    name: str
    module: str
    framework: str
    entries: list[str]
    reach: int  # 入口から届く関数の数
    named_by: str = "program"  # LLM が名付けたら "llm"（印を付ける）


@dataclass(frozen=True)
class Layer:
    id: str
    title: str
    role: str
    rank: int | None
    modules: list[str]
    by: str = "program"


@dataclass(frozen=True)
class Violation:
    src: str
    dst: str
    src_layer: str
    dst_layer: str
    line: int


@dataclass(frozen=True)
class LayersView:
    layers: list[Layer]
    violations: list[Violation] = field(default_factory=list)


def _module_of(node_id: str, by_id: dict[str, Node]) -> str:
    n = by_id.get(node_id)
    while n is not None and n.kind is not NodeKind.MODULE and n.parent is not None:
        n = by_id.get(n.parent)
    return n.id if n is not None else node_id


def _group_module(framework: str, kind: str, module: str) -> str:
    # DB の移行は 1 本ずつ別のファイルなので、入っているパッケージでまとめる
    if framework == "alembic" and kind == "migration" and "." in module:
        return module.rsplit(".", 1)[0]
    return module


def _short(module: str, common: list[str]) -> str:
    """同じフレームワークの機能に共通する前の部分を落とした名前。"""
    parts = module.split(".")
    rest = parts[len(common) :] if len(common) < len(parts) else parts[-1:]
    return ".".join(rest)


def features(code_map: CodeMap) -> list[Feature]:
    by_id = {n.id: n for n in code_map.nodes}
    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for e in code_map.entry_points:
        module = _group_module(e.framework, e.kind, _module_of(e.node_id, by_id))
        groups[(e.framework, module)].append(e.node_id)
    prefix: dict[str, list[str]] = {}
    for framework in {fw for fw, _ in groups}:
        mods = [m.split(".") for fw, m in groups if fw == framework]
        common: list[str] = []
        for parts in zip(*mods, strict=False):
            if len(set(parts)) != 1:
                break
            common.append(parts[0])
        if len(mods) == 1:
            common = mods[0][:-1]
        prefix[framework] = common
    out = []
    for (framework, module), entries in sorted(groups.items()):
        depth = reach(code_map, entries, FLOW_KINDS)
        funcs = sum(1 for i in depth if i in by_id and by_id[i].kind is NodeKind.FUNCTION)
        out.append(
            Feature(
                id=f"{framework}:{module}",
                name=_short(module, prefix[framework]),
                module=module,
                framework=framework,
                entries=sorted(set(entries)),
                reach=funcs,
            )
        )
    return out


def module_of(node_id: str, by_id: dict[str, Node]) -> str:
    """点の入っているモジュールの id。"""
    return _module_of(node_id, by_id)


def module_layers(code_map: CodeMap) -> dict[str, str]:
    """モジュールの id → 層の id。"""
    by_id = {n.id: n for n in code_map.nodes}
    api_by_entry = {
        _module_of(e.node_id, by_id)
        for e in code_map.entry_points
        if e.framework not in _ENTRY_NOT_API
    }
    layer_of: dict[str, str] = {}
    for n in code_map.nodes:
        if n.kind is NodeKind.MODULE:
            layer = classify_module(n.id)
            if n.id in api_by_entry and layer not in ("test", "migration"):
                layer = "api"
            layer_of[n.id] = layer
    return layer_of


def layers(code_map: CodeMap) -> LayersView:
    by_id = {n.id: n for n in code_map.nodes}
    layer_of = module_layers(code_map)
    rank = {lid: r for lid, _, _, r in LAYERS}
    violations = []
    for e in code_map.edges:
        if (
            e.kind not in _EDGE_KINDS
            or e.status is not EdgeStatus.RESOLVED
            or e.origin is not Origin.PROGRAM
            or e.dst is None
        ):
            continue
        sl = layer_of.get(_module_of(e.src, by_id), UNCLASSIFIED)
        dl = layer_of.get(_module_of(e.dst, by_id), UNCLASSIFIED)
        rs, rd = rank[sl], rank[dl]
        if rs is not None and rd is not None and rs > rd:
            violations.append(Violation(e.src, e.dst, sl, dl, e.line))
    violations.sort(key=lambda v: (v.src, v.line, v.dst))
    out = [
        Layer(lid, title, role, r, sorted(m for m, ly in layer_of.items() if ly == lid))
        for lid, title, role, r in LAYERS
    ]
    return LayersView(out, violations)
