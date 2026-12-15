import { render } from "@testing-library/react";
import { rich } from "./Prose";

test("AI の文の `名前` は、記号を消してコードの書体で出す（Issue #202）", () => {
  const { container } = render(<p>{rich("`get_db` は `Session` を返します。")}</p>);
  const codes = Array.from(container.querySelectorAll("code"));
  expect(codes.map((c) => c.textContent)).toEqual(["get_db", "Session"]);
  expect(container.textContent).toBe("get_db は Session を返します。");
});

test("閉じていない ` はそのまま残す", () => {
  const { container } = render(<p>{rich("a ` b")}</p>);
  expect(container.textContent).toBe("a ` b");
  expect(container.querySelector("code")).toBeNull();
});

test("``` で囲んだコードは、色付けしたコード欄にする（Issue #253）", () => {
  const { container } = render(
    <p>{rich("次のように保存します。\n```python\norder = Order(**form)\nreturn order\n```\n保存したら返します。")}</p>,
  );
  const block = container.querySelector("code.code-quote");
  expect(block).not.toBeNull();
  expect(block!.textContent).toBe("order = Order(**form)\nreturn order");
  expect(block!.querySelector(".hljs-keyword, .hljs-title, .hljs-built_in, span")).not.toBeNull();
  expect(container.textContent).toContain("次のように保存します。");
  expect(container.textContent).toContain("保存したら返します。");
  expect(container.textContent).not.toContain("```");
});

test("文の中の式は色付けし、ただの名前は札のまま", () => {
  const { container } = render(<p>{rich("`Depends(get_db)` で `get_db` を渡します。")}</p>);
  const codes = Array.from(container.querySelectorAll("code.ic"));
  expect(codes.map((c) => c.textContent)).toEqual(["Depends(get_db)", "get_db"]);
  expect(codes[0].classList.contains("expr")).toBe(true);
  expect(codes[1].classList.contains("expr")).toBe(false);
});
