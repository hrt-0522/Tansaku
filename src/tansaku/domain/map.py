"""コードの地図の形（docs/design/data.md）。どの道具にも寄らない。"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from enum import StrEnum


class NodeKind(StrEnum):
    MODULE = "module"
    CLASS = "class"
    FUNCTION = "function"


class ClassShape(StrEnum):
    UNKNOWN = "unknown"
    DECLARED_FIELDS = "declared_fields"
    INSTANCE_FIELDS = "instance_fields"
    EXCEPTION = "exception"


class EdgeKind(StrEnum):
    CONTAINS = "contains"  # 親 → 子（モジュール → 関数、クラス → メソッド、関数 → 中の関数）
    RETURNS = "returns"
    RESPONSE_MODEL = "response_model"
    RAISES = "raises"
    IMPORTS = "imports"
    CALLS = "calls"
    REFERENCES = "references"  # 呼ばずに値として使う（辞書に入れる・引数で渡す）
    DECORATED_BY = "decorated_by"
    DEPENDS = "depends"  # フレームワークが呼ぶ（FastAPI の Depends・dunder など）


class EdgeStatus(StrEnum):
    RESOLVED = "resolved"  # 結び先が 1 つに決まった
    CANDIDATE = "candidate"  # 結び先の候補（1 本のつながりが 1 つの候補）
    UNRESOLVED = "unresolved"  # 結べない。捨てずに理由付きで残す
    EXTERNAL = "external"  # 対象のリポジトリの外（標準ライブラリ・依存）


class Origin(StrEnum):
    """誰が足したか。LLM が足したものには必ず印を付ける（要件定義書の原則）。"""

    PROGRAM = "program"
    LLM = "llm"


class Confidence(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


@dataclass(frozen=True)
class Node:
    id: str
    kind: NodeKind
    name: str
    path: str
    line_start: int = 0
    line_end: int = 0
    parent: str | None = None
    class_shape: ClassShape = ClassShape.UNKNOWN


@dataclass(frozen=True)
class Edge:
    src: str
    dst: str | None
    kind: EdgeKind
    status: EdgeStatus
    reason: str | None = None
    raw: str | None = None  # 呼び出しの元の書き方（結べないときに見せる）
    line: int = 0
    origin: Origin = Origin.PROGRAM
    confidence: Confidence | None = None
    target: str | None = None  # 外のつながりが指す名前（例 sqlmodel.Session.add、builtins.len）
    route_methods: tuple[str, ...] | None = None
    route_path: str | None = None


@dataclass(frozen=True)
class EntryPoint:
    node_id: str
    framework: str
    kind: str
    method: str | None = None
    path: str | None = None
    route_name: str | None = None


@dataclass(frozen=True)
class MapKey:
    """地図は（リポジトリ・コミット・地図の形の版・アダプターの組）で 1 つ。"""

    repo: str
    commit: str
    schema_version: int
    adapters: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "adapters", tuple(sorted(set(self.adapters))))


@dataclass
class CodeMap:
    nodes: list[Node] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    entry_points: list[EntryPoint] = field(default_factory=list)


def check_map(m: CodeMap) -> list[str]:
    """地図の決まりに外れたところを返す。空なら守っている。"""
    errors: list[str] = []
    ids = {n.id for n in m.nodes}
    for node_id, count in sorted(Counter(n.id for n in m.nodes).items()):
        if count > 1:
            errors.append(f"点の id の重なり：{node_id}（{count} 個）")
    for n in m.nodes:
        if n.parent is not None and n.parent not in ids:
            errors.append(f"点 {n.id} の親 {n.parent} が無い")
    for e in m.edges:
        where = f"つながり {e.src} → {e.dst}（{e.kind}・{e.status}・{e.line} 行）"
        if e.src not in ids:
            errors.append(f"{where}：出る点 {e.src} が無い")
        if e.dst is not None and e.dst not in ids:
            errors.append(f"{where}：指す点 {e.dst} が無い")
        if e.status in (EdgeStatus.RESOLVED, EdgeStatus.CANDIDATE) and e.dst is None:
            errors.append(f"{where}：結び先が要る")
        if e.status in (EdgeStatus.UNRESOLVED, EdgeStatus.EXTERNAL) and e.dst is not None:
            errors.append(f"{where}：結べない・外のつながりは結び先を持たない")
        if e.status in (EdgeStatus.UNRESOLVED, EdgeStatus.CANDIDATE) and not e.reason:
            errors.append(f"{where}：理由が要る")
        if e.origin is Origin.LLM:
            if e.status is not EdgeStatus.CANDIDATE:
                errors.append(f"{where}：LLM が足したつながりは候補にする")
            if e.confidence is None:
                errors.append(f"{where}：LLM が足したつながりには確からしさが要る")
    for ep in m.entry_points:
        if ep.node_id not in ids:
            errors.append(f"入口 {ep.framework}:{ep.kind} の点 {ep.node_id} が無い")
    return errors
