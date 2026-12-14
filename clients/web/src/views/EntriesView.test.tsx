import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api, type Entry, type MapHead } from "../api";
import { EntriesView } from "./EntriesView";

const head: MapHead = {
  id: "m",
  root: "/r",
  name: "r",
  summary: { files: 1, nodes: {}, calls: {}, entry_points: 5, frameworks: { pytest: 1, click: 1, fastapi: 1, typer: 2 }, unreached_functions: 0 },
};

const e = (framework: string, id: string, file: string, extra: Partial<Entry> = {}): Entry => ({
  node_id: id, framework, kind: framework === "fastapi" ? "route" : framework === "pytest" ? "test" : "command", method: null, path: null, file, line: 3, ...extra,
});

const DATA: Record<string, Entry[]> = {
  fastapi: [e("fastapi", "app.api.root", "app/api.py", { method: "GET", path: "/" })],
  click: [e("click", "app.cli.a", "app/cli.py")],
  typer: [e("typer", "tools.x.main.b", "tools/x/main.py"), e("typer", "tools.y.main.c", "tools/y/main.py")],
  pytest: [e("pytest", "tests.t", "tests/test_a.py")],
};

beforeEach(() => {
  vi.spyOn(api, "entries").mockImplementation(async (_id, p = {}) => {
    const all = DATA[p.framework ?? ""] ?? [];
    const items = all.slice(p.offset ?? 0, (p.offset ?? 0) + (p.limit ?? 50));
    return { total: all.length, offset: p.offset ?? 0, limit: p.limit ?? null, items };
  });
});

test("同じ言葉の種類は 1 つのつまみにまとめ、決まった順に並べる（Issue #174）", async () => {
  render(<EntriesView head={head} onFlow={() => {}} />);
  const group = await screen.findByRole("group", { name: "入口の種類" });
  const names = within(group).getAllByRole("button").map((b) => b.textContent);
  expect(names).toEqual(["Web API 1", "コマンド 3", "テスト 1"]);
});

test("まとめたつまみは、中の種類の入口を続けて出し、無い列は出さない（Issue #174）", async () => {
  render(<EntriesView head={head} onFlow={() => {}} />);
  await screen.findByText("root");
  expect(screen.getByRole("columnheader", { name: "パス" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "コマンド 3" }));
  expect(await screen.findByText("c")).toBeInTheDocument();
  expect(screen.getByText("a")).toBeInTheDocument();
  expect(screen.queryByRole("columnheader", { name: "パス" })).not.toBeInTheDocument();
  expect(screen.queryByRole("columnheader", { name: "メソッド" })).not.toBeInTheDocument();
  expect(screen.queryByRole("columnheader", { name: "種類" })).not.toBeInTheDocument();
});

test("場所は 1 つ上のフォルダまで出し、同じ名前のファイルを見分けられる（Issue #174）", async () => {
  render(<EntriesView head={head} onFlow={() => {}} />);
  await screen.findByText("root");
  await userEvent.click(screen.getByRole("button", { name: "コマンド 3" }));
  expect(await screen.findByText("x/main.py:3")).toBeInTheDocument();
  expect(screen.getByText("y/main.py:3")).toBeInTheDocument();
});

test("2 つの種類で入口になる同じ関数は 1 行にする（Issue #174）", async () => {
  DATA.click = [e("click", "app.cli.a", "app/cli.py"), e("click", "tools.x.main.b", "tools/x/main.py")];
  const h = { ...head, summary: { ...head.summary, frameworks: { ...head.summary.frameworks, click: 2 } } };
  render(<EntriesView head={h} onFlow={() => {}} />);
  await screen.findByText("root");
  await userEvent.click(screen.getByRole("button", { name: "コマンド 4" }));
  await screen.findByText("c");
  expect(screen.getAllByText("b")).toHaveLength(1);
});
