"""地図の形（点・つながり・入口）。どの道具にも寄らない。"""

from __future__ import annotations

from dataclasses import dataclass, field

# つながりの種類
CONTAINS = "contains"  # 親 → 子（モジュール → 関数、クラス → メソッド、関数 → 中の関数）
IMPORTS = "imports"
CALLS = "calls"
REFERENCES = "references"  # 呼ばずに関数を値として使う（辞書に入れる・引数で渡す）
DECORATED_BY = "decorated_by"
DEPENDS = "depends"  # フレームワークが呼ぶ（FastAPI の Depends）

# つながりの状態
RESOLVED = "resolved"
CANDIDATE = "candidate"  # プログラムで候補まで絞れた（getattr の接頭辞・辞書での振り分け）
UNRESOLVED = "unresolved"  # 結べない。捨てずに残す
EXTERNAL = "external"  # 対象のリポジトリの外（標準ライブラリ・依存）


@dataclass(frozen=True)
class Node:
    id: str
    kind: str  # module / class / function
    name: str
    path: str
    line_start: int = 0
    line_end: int = 0
    parent: str | None = None


@dataclass(frozen=True)
class Edge:
    src: str
    dst: str | None
    kind: str
    status: str
    reason: str | None = None
    raw: str | None = None
    line: int = 0


@dataclass(frozen=True)
class EntryPoint:
    node_id: str
    framework: str
    kind: str
    method: str | None = None
    path: str | None = None


@dataclass
class Graph:
    nodes: list[Node] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    entry_points: list[EntryPoint] = field(default_factory=list)


@dataclass(frozen=True)
class TraceRow:
    depth: int
    src: str
    dst: str | None
    kind: str
    status: str
    reason: str | None
    raw: str | None
    line: int
