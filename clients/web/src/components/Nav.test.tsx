import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Nav } from "./Nav";

test("見方を読む順に並べ、選んだものに印を付ける", () => {
  render(<Nav current="features" onSelect={() => {}} />);
  const names = screen.getAllByRole("button").map((b) => b.getAttribute("data-view"));
  expect(names.slice(0, 9)).toEqual(["overview", "guide", "code", "arch", "features", "entries", "flow", "io", "roadmap"]);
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


test("ロードマップを主役にし、資料は見出しの下に一段下げて並べる。「読み方」という言葉は使わない", () => {
  render(<Nav current="guide" onSelect={() => {}} />);
  expect(screen.getByRole("button", { name: /^ロードマップ/ })).toHaveAttribute("data-view", "guide");
  const group = screen.getByRole("group", { name: "資料（自分で調べる）" });
  const inside = Array.from(group.querySelectorAll("button")).map((b) => b.getAttribute("data-view"));
  expect(inside).toEqual(["arch", "features", "entries", "flow", "io", "roadmap"]);
  expect(document.body.textContent).not.toMatch(/読み方/);
});

test("左の欄の小さな説明は、1 行に収まる短さにする（Issue #161）", async () => {
  const { NAV, OVERVIEW, GUIDE } = await import("./Nav");
  for (const n of [OVERVIEW, GUIDE, ...NAV]) expect(n.sub.length).toBeLessThanOrEqual(14);
});
