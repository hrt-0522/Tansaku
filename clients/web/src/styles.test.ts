// カードの見た目の決まり（Issue #119・#133）。文字をはみ出させず、中身の高さのまま出す。
import css from "./styles.css?raw";

const rule = (selector: string) => {
  const m = css.match(new RegExp(`(^|\\n)${selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")} \\{([^}]*)\\}`));
  return m ? m[2] : "";
};

test("カードは中身の高さのまま出し、中にスクロールを作らない（Issue #133）", () => {
  const card = rule(".card");
  expect(card).not.toMatch(/resize:/);
  expect(card).not.toMatch(/overflow: auto/);
  expect(card).toMatch(/min-width: 0/);
});

test("カードの中の長い名前やパスは折り返す", () => {
  expect(rule(".card")).toMatch(/overflow-wrap: anywhere/);
});

test("表の箱も大きさを変える取っ手を付けない", () => {
  expect(rule(".table-box")).not.toMatch(/resize:/);
});

test("本文とコードの書体を同梱し、それを先頭に指定する（Issue #154）", async () => {
  const root = rule(":root");
  expect(root).toMatch(/font-family: "Noto Sans JP Variable"/);
  expect(root).toMatch(/--mono: "JetBrains Mono Variable"/);
  const main = (await import("./main.tsx?raw")).default as string;
  expect(main).toMatch(/@fontsource-variable\/noto-sans-jp/);
  expect(main).toMatch(/@fontsource-variable\/jetbrains-mono/);
});

test("文字は 12px より小さくせず、本文は 15px・行間 1.75 にする（Issue #154）", () => {
  const sizes = [...css.matchAll(/font-size: ([0-9.]+)px/g)].map((m) => Number(m[1]));
  expect(Math.min(...sizes)).toBeGreaterThanOrEqual(12);
  const root = rule(":root");
  expect(root).toMatch(/font-size: 15px/);
  expect(root).toMatch(/line-height: 1.75/);
});

test("上の帯は 1 段に保つ（Issue #161）", () => {
  expect(rule(".topbar")).toMatch(/flex-wrap: nowrap/);
});

test("フォルダの木は「名前｜棒｜数」の 3 列にそろえる（Issue #170）", () => {
  expect(rule(".tree li")).toMatch(/display: grid/);
});

test("教科書のステップの列は枠でスクロールさせず、コードの欄は画面に止める（Issue #206）", () => {
  const walk = rule(".walk");
  expect(walk).not.toMatch(/overflow: auto/);
  expect(walk).not.toMatch(/max-height/);
  const code = rule(".walk-code");
  expect(code).toMatch(/position: sticky/);
  expect(code).toMatch(/top: 0/);
  expect(rule(".course-walk")).toMatch(/align-items: flex-start/);
});

test("欄が狭いときは、コードを上、ステップを下に並べる（Issue #206）", () => {
  expect(css).toMatch(/@container walk \(max-width: 820px\) \{[^@]*\.walk-code \{[^}]*order: -1/);
  expect(rule(".course-walk-box")).toMatch(/container: walk \/ inline-size/);
});

test("分かれ道と出口の行は、語の途中で折り返さない（Issue #206）", () => {
  expect(rule(".outline-body")).toMatch(/overflow-wrap: break-word/);
  expect(rule(".outline-body")).not.toMatch(/anywhere/);
});

test("教科書の章では、ステップとコードの箱だけ最大幅をやめて窓の右端まで使う（Issue #245）", () => {
  expect(rule(".course-page")).toMatch(/max-width: none/);
  // 文章は読みやすい幅のまま
  expect(rule(".course-page > *")).toMatch(/max-width: 1100px/);
  expect(rule(".course-page > .course-walk-box")).toMatch(/max-width: none/);
});

test("仕切りのつまみは点の模様にせず、細い棒 1 本にする（Issue #243）", () => {
  // 点が集まった模様は、苦手な人に強い不快感を与える。画面のどこにも使わない
  expect(css).not.toMatch(/radial-gradient/);
  const grip = rule(".splitter-grip");
  expect(grip).toMatch(/width: 4px/);
  expect(grip).toMatch(/border-radius: 2px/);
});
