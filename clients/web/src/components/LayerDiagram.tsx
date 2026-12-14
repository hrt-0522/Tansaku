// 層の依存の図（ADR 0045、Issue #155）。層を上から下へ積み、つながりを矢印で描く。
// 配置は layerLayout.ts が決める（線と数字が重ならない）。アーキテクチャと責務・概要の画面で使う。
import type { LayerGraph } from "../api";
import { layout } from "./layerLayout";

type Edge = LayerGraph["edges"][number];
type Layer = LayerGraph["layers"][number];

const BAD = new Set<Edge["direction"]>(["skip", "reverse"]);

export const edgeKey = (e: Edge) => `${e.src}>${e.dst}`;

type Props = { layers: Layer[]; edges: Edge[]; picked?: string | null; onPick?: (key: string | null) => void };

export function LayerDiagram({ layers, edges, picked = null, onPick }: Props) {
  const g = layout(layers, edges);
  return (
    <svg
      role="img"
      aria-label="層の依存の図"
      viewBox={`0 0 ${g.width} ${g.height}`}
      style={{ maxWidth: g.width }}
      className={`layer-svg${picked ? " has-pick" : ""}`}
    >
      <defs>
        <marker id="ld-arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" markerUnits="userSpaceOnUse" orient="auto">
          <path d="M0,0 L10,5 L0,10 z" className="ld-head" />
        </marker>
        <marker id="ld-arr-bad" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="10" markerHeight="10" markerUnits="userSpaceOnUse" orient="auto">
          <path d="M0,0 L10,5 L0,10 z" className="ld-head bad" />
        </marker>
        <marker id="ld-arr-on" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="10" markerHeight="10" markerUnits="userSpaceOnUse" orient="auto">
          <path d="M0,0 L10,5 L0,10 z" className="ld-head on" />
        </marker>
      </defs>
      {g.boxes.map((b) => (
        <g key={b.id} className="ld-box">
          <rect x={b.x} y={b.y} width={b.w} height={b.h} rx={10} />
          <text x={b.x + b.w / 2} y={b.y + b.h / 2 - 3} textAnchor="middle" className="ld-title">
            {b.title}
          </text>
          <text x={b.x + b.w / 2} y={b.y + b.h / 2 + 16} textAnchor="middle" className="ld-sub">
            {b.modules} モジュール
          </text>
        </g>
      ))}
      {g.edges.map((r) => {
        const e = r.edge;
        const isBad = BAD.has(e.direction);
        const on = picked === edgeKey(e);
        const head = on && !isBad ? "ld-arr-on" : isBad ? "ld-arr-bad" : "ld-arr";
        const l = r.label;
        return (
          <g
            key={edgeKey(e)}
            className={`ld-edge ${e.direction}${isBad ? " bad" : ""}${on ? " on" : ""}`}
            onClick={onPick ? () => onPick(on ? null : edgeKey(e)) : undefined}
          >
            <path d={r.d} className="ld-line" style={{ strokeWidth: on ? r.width + 1.5 : r.width }} markerEnd={`url(#${head})`} />
            <path d={r.d} className="ld-hit" />
            <rect x={l.x - l.w / 2} y={l.y - l.h / 2} width={l.w} height={l.h} rx={l.h / 2} className="ld-tag" />
            <text x={l.x} y={l.y + 4.5} textAnchor="middle" className="ld-n">
              {l.text}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
