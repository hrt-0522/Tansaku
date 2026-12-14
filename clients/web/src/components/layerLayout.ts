// 層の図の配置（Issue #155）。層を上から下へ積み、線と数字が重ならないように座標を決める。
// - となりの層へ下る矢印：箱のあいだに、まっすぐ短く
// - 層を飛び越して下る矢印：右側のレーン。逆向き（上へ戻る）矢印：左側のレーン
// - レーンは、縦の通り道が重なる矢印どうしで分け、長いものほど外に置く（交差が減る）
// - 箱の横の出入りの点は、ずらして並べる。数字の札は箱のあいだのすき間に置く
import type { LayerGraph } from "../api";

type Edge = LayerGraph["edges"][number];
type Layer = LayerGraph["layers"][number];
type Pt = { x: number; y: number };
export type Side = "right" | "left" | "mid";
export type Box = { id: string; title: string; modules: number; x: number; y: number; w: number; h: number };
export type Label = { x: number; y: number; w: number; h: number; text: string };
export type Routed = {
  edge: Edge;
  route: "straight" | "lane";
  side: Side;
  lane: number;
  top: number;
  bottom: number;
  from: Pt;
  to: Pt;
  d: string;
  width: number;
  label: Label;
};
export type Layout = { width: number; height: number; boxes: Box[]; edges: Routed[] };

const BOX_W = 260;
const MIN_H = 60;
const PORT_GAP = 13;
const GAP = 56;
const LANE = 40;
const FIRST = 34;
const PAD = 16;
const LABEL_H = 20;
const R = 8;

const labelW = (n: number) => 12 + 8 * String(n).length;

export function layout(layers: Layer[], edges: Edge[]): Layout {
  const idx = new Map(layers.map((l, i) => [l.id, i]));
  type Item = { e: Edge; s: number; t: number; side: Side; lane: number };
  const items: Item[] = [];
  for (const e of edges) {
    const s = idx.get(e.src);
    const t = idx.get(e.dst);
    if (s === undefined || t === undefined || s === t) continue;
    const side: Side = t === s + 1 ? "mid" : t > s ? "right" : "left";
    items.push({ e, s, t, side, lane: 0 });
  }

  // レーン：短いものから順に、重なるもののうち一番外の 1 つ外へ。
  for (const side of ["right", "left"] as const) {
    const list = items.filter((i) => i.side === side).sort((a, b) => Math.abs(a.t - a.s) - Math.abs(b.t - b.s) || Math.min(a.s, a.t) - Math.min(b.s, b.t));
    const done: Item[] = [];
    for (const it of list) {
      const lo = Math.min(it.s, it.t);
      const hi = Math.max(it.s, it.t);
      let lane = 1;
      for (const o of done) {
        const olo = Math.min(o.s, o.t);
        const ohi = Math.max(o.s, o.t);
        if (lo < ohi && olo < hi) lane = Math.max(lane, o.lane + 1);
      }
      it.lane = lane;
      done.push(it);
    }
  }
  const lanes = (side: Side) => Math.max(0, ...items.filter((i) => i.side === side).map((i) => i.lane));
  const leftW = lanes("left") ? FIRST + (lanes("left") - 1) * LANE + LANE / 2 : 0;
  const rightW = lanes("right") ? FIRST + (lanes("right") - 1) * LANE + LANE / 2 : 0;
  const boxX = PAD + leftW;

  // 箱ごと・側ごとの出入りの点の並び（上から）。
  type Port = { it: Item; end: "out" | "in" };
  const ports = new Map<string, Port[]>();
  const key = (box: number, side: Side) => `${box}:${side}`;
  for (const side of ["right", "left"] as const) {
    for (let b = 0; b < layers.length; b++) {
      const outs = items.filter((i) => i.side === side && i.s === b);
      const ins = items.filter((i) => i.side === side && i.t === b);
      let list: Port[];
      if (side === "right") {
        // 上から入ってくるもの（内が上）→ 下へ出ていくもの（外が上）
        list = [
          ...ins.sort((a, c) => a.lane - c.lane).map((it) => ({ it, end: "in" as const })),
          ...outs.sort((a, c) => c.lane - a.lane).map((it) => ({ it, end: "out" as const })),
        ];
      } else {
        // 上へ出ていくもの（内が上）→ 下から入ってくるもの（外が上）
        list = [
          ...outs.sort((a, c) => a.lane - c.lane).map((it) => ({ it, end: "out" as const })),
          ...ins.sort((a, c) => c.lane - a.lane).map((it) => ({ it, end: "in" as const })),
        ];
      }
      ports.set(key(b, side), list);
    }
  }

  const boxes: Box[] = [];
  let y = PAD;
  for (let b = 0; b < layers.length; b++) {
    const n = Math.max(ports.get(key(b, "right"))?.length ?? 0, ports.get(key(b, "left"))?.length ?? 0);
    const h = Math.max(MIN_H, PORT_GAP * (n + 1));
    const l = layers[b];
    boxes.push({ id: l.id, title: l.title, modules: l.modules, x: boxX, y, w: BOX_W, h });
    y += h + GAP;
  }
  const height = y - GAP + PAD;
  const width = boxX + BOX_W + rightW + PAD;
  const portPt = (b: number, side: Side, it: Item, end: "in" | "out"): Pt => {
    const list = ports.get(key(b, side)) ?? [];
    const j = list.findIndex((p) => p.it === it && p.end === end);
    const box = boxes[b];
    return { x: side === "right" ? box.x + box.w : box.x, y: box.y + ((j + 1) * box.h) / (list.length + 1) };
  };
  const gapMid = (upperBox: number) => boxes[upperBox].y + boxes[upperBox].h + GAP / 2;

  const max = Math.max(1, ...items.map((i) => i.e.count));
  const routed: Routed[] = items.map((it) => {
    const width = 1.5 + 3 * Math.sqrt(it.e.count / max);
    const w = labelW(it.e.count);
    const text = String(it.e.count);
    if (it.side === "mid") {
      const a = boxes[it.s];
      const b = boxes[it.t];
      const x = a.x + a.w / 2;
      const from = { x, y: a.y + a.h };
      const to = { x, y: b.y - 2 };
      return {
        edge: it.e, route: "straight", side: "mid", lane: 0, top: from.y, bottom: to.y, from, to,
        d: `M ${x} ${from.y} L ${x} ${to.y}`, width,
        label: { x: x + 14 + w / 2, y: gapMid(it.s), w, h: LABEL_H, text },
      };
    }
    const sx = it.side === "right" ? 1 : -1;
    const from = portPt(it.s, it.side, it, "out");
    const to = portPt(it.t, it.side, it, "in");
    const lx = (it.side === "right" ? boxX + BOX_W : boxX) + sx * (FIRST + (it.lane - 1) * LANE);
    const sy = to.y > from.y ? 1 : -1;
    const d =
      `M ${from.x} ${from.y} L ${lx - sx * R} ${from.y} Q ${lx} ${from.y} ${lx} ${from.y + sy * R} ` +
      `L ${lx} ${to.y - sy * R} Q ${lx} ${to.y} ${lx - sx * R} ${to.y} L ${to.x + sx * 2} ${to.y}`;
    // 札は、出ていく箱のすぐ外のすき間（下りなら下、上りなら上）に置く。
    const ly = sy > 0 ? gapMid(it.s) : gapMid(it.s - 1);
    return {
      edge: it.e, route: "lane", side: it.side, lane: it.lane,
      top: Math.min(from.y, to.y), bottom: Math.max(from.y, to.y), from, to, d, width,
      label: { x: lx, y: ly, w, h: LABEL_H, text },
    };
  });
  return { width, height, boxes, edges: routed };
}
