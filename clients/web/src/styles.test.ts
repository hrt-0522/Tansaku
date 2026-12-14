// カードの見た目の決まり（Issue #119）。文字をはみ出させず、大きさを変えられ、小さくしたら中でスクロールする。
import css from "./styles.css?raw";

const rule = (selector: string) => {
  const m = css.match(new RegExp(`(^|\\n)${selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")} \\{([^}]*)\\}`));
  return m ? m[2] : "";
};

test("カードは大きさを変えられ、はみ出した分はスクロールする", () => {
  const card = rule(".card");
  expect(card).toMatch(/resize: both/);
  expect(card).toMatch(/overflow: auto/);
  expect(card).toMatch(/min-width: 0/);
});

test("カードの中の長い名前やパスは折り返す", () => {
  expect(rule(".card")).toMatch(/overflow-wrap: anywhere/);
});

test("入出力のカードは、幅が足りなければ下へ折り返して並ぶ", () => {
  expect(rule(".io-grid")).toMatch(/auto-fit/);
});
