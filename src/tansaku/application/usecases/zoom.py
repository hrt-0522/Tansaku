"""案内役のユースケース：流れを段で絞る（要件定義書 7.5・ADR 0014）。LLM は使わない。

- 段 1（サービス）：層をまたぐ呼び出しだけを出す。同じ層の中のつながりは飛ばし、見える点
  （入口か、層をまたいで入った点）につなぎ直す。飛ばした点は via に残す
- 段 2（関数）：流れのつながりを全部出す。外の呼び出しは既定で畳み、畳んだ数を出す
- 段 3（変数）：地図に値の流れを足すまでは出さない（ZoomNotReady）

分岐（if・例外）を段 1 に出すのは、地図に分岐の事実を足してから。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from tansaku.application.usecases.architecture import module_layers, module_of
from tansaku.application.usecases.flow import FlowRow, flow
from tansaku.domain.map import CodeMap, Edge, EdgeStatus


class ZoomNotReady(ValueError):
    """その段はまだ出せない。"""


@dataclass(frozen=True)
class ZoomRow:
    depth: int
    edge: Edge
    src: str  # 段 1 では見える点につなぎ直した出る点
    via: str | None = None  # 段 1 で飛ばした、本当に呼んでいる点

    @property
    def dst(self) -> str | None:
        return self.edge.dst


@dataclass(frozen=True)
class ZoomedFlow:
    zoom: int
    rows: list[ZoomRow]
    hidden: int = 0  # 段で出さなかったつながりの数
    collapsed: dict[str, int] = field(default_factory=dict)  # 畳んだつながりの種類ごとの数


def zoom_flow(
    code_map: CodeMap,
    entry: str,
    *,
    zoom: int = 2,
    external: bool = False,
    max_depth: int | None = None,
) -> ZoomedFlow:
    if zoom == 3:
        raise ZoomNotReady("段 3（変数）は、地図に値の流れを足してから出す")
    rows = flow(code_map, entry, max_depth=max_depth)
    if zoom == 1:
        return _services(code_map, entry, rows)
    shown = [ZoomRow(r.depth, r.edge, r.edge.src) for r in rows]
    if external:
        return ZoomedFlow(2, shown)
    kept = [r for r in shown if r.edge.status is not EdgeStatus.EXTERNAL]
    n = len(shown) - len(kept)
    return ZoomedFlow(2, kept, hidden=n, collapsed={"external": n} if n else {})


def _services(code_map: CodeMap, entry: str, rows: list[FlowRow]) -> ZoomedFlow:
    by_id = {n.id: n for n in code_map.nodes}
    layer_of = module_layers(code_map)

    def layer(node: str) -> str:
        return layer_of.get(module_of(node, by_id), "")

    visible: dict[str, str] = {entry: entry}  # 点 → その点を表す見える点
    depth: dict[str, int] = {entry: 0}
    out: list[ZoomRow] = []
    seen: set[tuple[str, str]] = set()
    for r in rows:  # 深さの順に並んでいる
        e = r.edge
        if e.dst is None or e.status is EdgeStatus.EXTERNAL or e.src not in visible:
            continue
        shown_src = visible[e.src]
        if layer(e.dst) != layer(e.src):
            if (shown_src, e.dst) not in seen:
                seen.add((shown_src, e.dst))
                d = depth[shown_src] + 1
                via = None if shown_src == e.src else e.src
                out.append(ZoomRow(d, e, shown_src, via))
                depth.setdefault(e.dst, d)
            visible.setdefault(e.dst, e.dst)
        else:
            visible.setdefault(e.dst, shown_src)
    return ZoomedFlow(1, out, hidden=len(rows) - len(out))
