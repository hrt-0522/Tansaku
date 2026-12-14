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
