import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Nav } from "./Nav";

test("見方を読む順に並べ、選んだものに印を付ける", () => {
  render(<Nav current="features" onSelect={() => {}} />);
  const names = screen.getAllByRole("button").map((b) => b.getAttribute("data-view"));
  expect(names.slice(0, 9)).toEqual(["overview", "guide", "code", "roadmap", "arch", "features", "entries", "flow", "io"]);
  expect(screen.getByRole("button", { name: /機能一覧/ })).toHaveAttribute("aria-current", "page");
});

test("押すと見方が変わる", async () => {
  const seen: string[] = [];
  render(<Nav current="roadmap" onSelect={(v) => seen.push(v)} />);
  await userEvent.click(screen.getByRole("button", { name: /エントリーポイント/ }));
  expect(seen).toEqual(["entries"]);
});

test("問題モードを開ける", async () => {
  const seen: string[] = [];
  render(<Nav current="guide" onSelect={(v) => seen.push(v)} />);
  await userEvent.click(screen.getByRole("button", { name: /問題モード/ }));
  expect(seen).toEqual(["quiz"]);
});
