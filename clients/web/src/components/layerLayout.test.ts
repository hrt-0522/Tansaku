// 層の図の配置（Issue #155）。線と数字が重ならないことを、座標で確かめる。
import { layout } from "./layerLayout";
import type { LayerGraph } from "../api";

type E = LayerGraph["edges"][number];
const L = (id: string) => ({ id, title: id, role: "", rank: null, modules: 1 });
const E = (src: string, dst: string, count: number, direction: E["direction"]): E => ({ src, dst, count, direction, examples: [] });

// API・処理・モデル・外とのつなぎ・未分類 の 5 層で、飛び越し・逆向きを多く混ぜる。
const layers = ["api", "svc", "model", "infra", "other"].map(L);
const edges = [
  E("api", "svc", 57, "down"),
  E("api", "model", 7, "skip"),
  E("api", "infra", 18, "skip"),
  E("api", "other", 2, "skip"),
  E("svc", "model", 14, "down"),
  E("svc", "infra", 30, "skip"),
  E("model", "infra", 5, "down"),
  E("infra", "svc", 3, "reverse"),
  E("model", "api", 1, "reverse"),
  E("other", "svc", 4, "reverse"),
];
const g = layout(layers, edges);
const order = layers.map((l) => l.id);

test("どの矢印も描かれる", () => {
  expect(g.edges).toHaveLength(edges.length);
});

test("となりの層へ下る矢印は、箱のあいだにまっすぐ描く", () => {
  const e = g.edges.find((x) => x.edge.src === "api" && x.edge.dst === "svc")!;
  expect(e.route).toBe("straight");
});

test("箱の同じ側で、出入りの点が重ならない", () => {
  const seen = new Set<string>();
  for (const e of g.edges.filter((x) => x.route !== "straight")) {
    for (const p of [e.from, e.to]) {
      const k = `${e.side}:${p.x}:${p.y}`;
      expect(seen.has(k)).toBe(false);
      seen.add(k);
    }
  }
});

test("同じ側で、縦の通り道が重なる矢印は、別のレーンを通る。長いほど外", () => {
  const side = g.edges.filter((x) => x.route !== "straight");
  for (const a of side)
    for (const b of side) {
      if (a === b || a.side !== b.side) continue;
      const overlap = a.top < b.bottom && b.top < a.bottom;
      if (overlap) expect(a.lane).not.toBe(b.lane);
      const span = (x: typeof a) => Math.abs(order.indexOf(x.edge.src) - order.indexOf(x.edge.dst));
      if (overlap && span(a) > span(b)) expect(a.lane).toBeGreaterThan(b.lane);
    }
});

test("数字の札どうしは重ならない", () => {
  const ls = g.edges.map((e) => e.label);
  for (let i = 0; i < ls.length; i++)
    for (let j = i + 1; j < ls.length; j++) {
      const a = ls[i], b = ls[j];
      const apart = a.x + a.w / 2 <= b.x - b.w / 2 || b.x + b.w / 2 <= a.x - a.w / 2 || a.y + a.h / 2 <= b.y - b.h / 2 || b.y + b.h / 2 <= a.y - a.h / 2;
      expect(apart).toBe(true);
    }
});

test("数字の札は箱の上に乗らない", () => {
  for (const e of g.edges)
    for (const b of g.boxes) {
      const l = e.label;
      const inside = l.x + l.w / 2 > b.x && l.x - l.w / 2 < b.x + b.w && l.y + l.h / 2 > b.y && l.y - l.h / 2 < b.y + b.h;
      expect(inside).toBe(false);
    }
});

test("線の太さは本数に合わせる", () => {
  const w = (s: string, d: string) => g.edges.find((x) => x.edge.src === s && x.edge.dst === d)!.width;
  expect(w("api", "svc")).toBeGreaterThan(w("model", "api"));
});

test("図の幅は、すべてのレーンと箱を収める", () => {
  for (const e of g.edges) {
    expect(e.label.x - e.label.w / 2).toBeGreaterThanOrEqual(0);
    expect(e.label.x + e.label.w / 2).toBeLessThanOrEqual(g.width);
  }
});
