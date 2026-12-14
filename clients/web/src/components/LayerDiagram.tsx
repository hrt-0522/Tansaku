// 層の依存の図（ADR 0045）。層を上から下へ並べ、層どうしのつながりを矢印で描く。
// アーキテクチャと責務の画面と、概要の画面（Issue #137）で使う。
import type { LayerGraph } from "../api";

type Edge = LayerGraph["edges"][number];
type Layer = LayerGraph["layers"][number];

const BAD = new Set<Edge["direction"]>(["skip", "reverse"]);
const BOX_X = 150;
const BOX_W = 220;
const BOX_H = 44;
const GAP = 34;

export const edgeKey = (e: Edge) => `${e.src}>${e.dst}`;

type Props = { layers: Layer[]; edges: Edge[]; picked?: string | null; onPick?: (key: string | null) => void };

export function LayerDiagram({ layers, edges, picked = null, onPick }: Props) {
  const y = new Map(layers.map((l, i) => [l.id, 16 + i * (BOX_H + GAP)]));
  const height = 32 + layers.length * (BOX_H + GAP) - GAP;
  let right = 0;
  let left = 0;
  const arcs = edges
    .filter((e) => y.has(e.src) && y.has(e.dst))
    .map((e) => {
      const ys = (y.get(e.src) ?? 0) + BOX_H / 2;
      const yd = (y.get(e.dst) ?? 0) + BOX_H / 2;
      const up = yd < ys;
      // 下へ向かう矢印は右側、上へ戻る（逆向き）矢印は左側に描く。
      const n = up ? left++ : right++;
      const x0 = up ? BOX_X : BOX_X + BOX_W;
      const bend = up ? -(30 + n * 22) : 30 + n * 22;
      const d = `M ${x0} ${ys - 6} C ${x0 + bend} ${ys - 6}, ${x0 + bend} ${yd + 6}, ${x0 + (up ? -4 : 4)} ${yd + 6}`;
      return { e, d, lx: x0 + bend * 0.78, ly: (ys + yd) / 2 };
    });
  return (
    <svg role="img" aria-label="層の依存の図" viewBox={`0 0 520 ${height}`} className="layer-svg">
      <defs>
        <marker id="arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M0,0 L10,5 L0,10 z" className="arr-ok" />
        </marker>
        <marker id="arr-bad" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M0,0 L10,5 L0,10 z" className="arr-bad" />
        </marker>
      </defs>
      {layers.map((l) => (
        <g key={l.id} className="layer-box">
          <rect x={BOX_X} y={y.get(l.id)} width={BOX_W} height={BOX_H} rx={8} />
          <text x={BOX_X + BOX_W / 2} y={(y.get(l.id) ?? 0) + 20} textAnchor="middle" className="lb-title">
            {l.title}
          </text>
          <text x={BOX_X + BOX_W / 2} y={(y.get(l.id) ?? 0) + 36} textAnchor="middle" className="lb-sub">
            {l.modules} モジュール
          </text>
        </g>
      ))}
      {arcs.map(({ e, d, lx, ly }) => {
        const isBad = BAD.has(e.direction);
        const on = picked === edgeKey(e);
        return (
          <g key={edgeKey(e)} className="dep-g" onClick={onPick ? () => onPick(on ? null : edgeKey(e)) : undefined}>
            <path d={d} className={`dep ${e.direction}${isBad ? " bad" : ""}${on ? " on" : ""}`} markerEnd={`url(#${isBad ? "arr-bad" : "arr"})`} />
            <path d={d} className="dep-hit" />
            <text x={lx} y={ly} textAnchor="middle" className={`dep-n${isBad ? " bad" : ""}`}>
              {e.count}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
