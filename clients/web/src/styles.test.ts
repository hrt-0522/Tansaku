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
