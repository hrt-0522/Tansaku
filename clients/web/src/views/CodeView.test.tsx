import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api } from "../api";
import { CodeView } from "./CodeView";

beforeEach(() => {
  vi.spyOn(api, "files").mockResolvedValue({
    items: [
      { path: "app/main.py", module: "app.main", functions: 1, classes: 0, aside: false },
      { path: "app/svc.py", module: "app.svc", functions: 1, classes: 0, aside: false },
    ],
  });
  vi.spyOn(api, "source").mockResolvedValue({ file: "app/main.py", start: 1, end: 3, total: 3, lines: ["def run():", "    return place(1)", ""] });
  vi.spyOn(api, "outline").mockResolvedValue({
    file: "app/main.py",
    module: "app.main",
    defs: [{ id: "app.main.run", kind: "function", name: "run", line: 1, line_end: 2, parent: "app.main" }],
    calls: [
      { line: 2, src: "app.main.run", raw: "place", dst: "app.svc.place", status: "resolved", reason: null, kind: "calls", target: null, origin: "program", dst_file: "app/svc.py", dst_line: 5 },
    ],
  });
  vi.spyOn(api, "links").mockResolvedValue({
    node: { id: "app.main.run", kind: "function", name: "run", file: "app/main.py", line: 1, line_end: 2, module: "app.main" },
    callers: [{ src: "app.cli.go", name: "go", file: "app/cli.py", line: 9, status: "resolved" }],
    callees: [],
  });
});

test("ファイルの木とソースを出し、呼び出しの名前を押すと定義へ移る", async () => {
  const go = vi.fn();
  render(<CodeView mapId="m" file="app/main.py" line={2} onGo={go} />);
  expect(await screen.findByRole("button", { name: "main.py" })).toBeInTheDocument();
  const xref = await screen.findByRole("link", { name: "place" });
  await userEvent.click(xref);
  expect(go).toHaveBeenCalledWith("app/svc.py", 5);
});

test("いる行の関数の、呼ぶ元を出し、押すとそこへ移る", async () => {
  const go = vi.fn();
  render(<CodeView mapId="m" file="app/main.py" line={2} onGo={go} />);
  const side = await screen.findByRole("complementary", { name: "この関数" });
  expect(await within(side).findByText("run")).toBeInTheDocument();
  await userEvent.click(await within(side).findByRole("button", { name: /go/ }));
  expect(go).toHaveBeenCalledWith("app/cli.py", 9);
});

test("ファイルが選ばれていなければ、木から選ぶように言う", async () => {
  render(<CodeView mapId="m" onGo={() => {}} />);
  expect(await screen.findByText(/左の木からファイルを選ぶ/)).toBeInTheDocument();
});

test("ファイルの木とソース、ソースとこの関数の間の幅を、つかんで変えられる", async () => {
  localStorage.clear();
  render(<CodeView mapId="m" file="app/main.py" line={2} onGo={() => {}} />);
  const tree = await screen.findByRole("separator", { name: "ファイルの木の幅" });
  const side = screen.getByRole("separator", { name: "「この関数」の幅" });
  const before = Number(tree.getAttribute("aria-valuenow"));
  tree.focus();
  await userEvent.keyboard("{ArrowRight}");
  expect(Number(tree.getAttribute("aria-valuenow"))).toBeGreaterThan(before);
  const s0 = Number(side.getAttribute("aria-valuenow"));
  side.focus();
  await userEvent.keyboard("{ArrowLeft}");
  expect(Number(side.getAttribute("aria-valuenow"))).toBeGreaterThan(s0);
});

const FN_INSIDE = {
  kind: "function" as const,
  node: { id: "app.main.run", kind: "function", name: "run", file: "app/main.py", line: 1, line_end: 2 },
  owner: null,
  params: [{ name: "n", kind: "param", line: 1, annotation: "int", default: "3", assigned: [], used: [2] }],
  locals: [{ name: "total", kind: "assign", line: 2, annotation: null, default: null, assigned: [2], used: [], node: null }],
  attrs: [],
  returns: [2],
};

test("関数の中身（引数・中の変数）は畳んであり、開くと行へ飛べる", async () => {
  vi.spyOn(api, "inside").mockResolvedValue(FN_INSIDE);
  const go = vi.fn();
  render(<CodeView mapId="m" file="app/main.py" line={2} onGo={go} />);
  const side = await screen.findByRole("complementary", { name: "この関数" });
  const summary = await within(side).findByText(/中身：引数 1・変数 1/);
  const details = summary.closest("details")!;
  expect(details.open).toBe(false);
  await userEvent.click(summary);
  expect(within(details).getByText("int")).toBeInTheDocument();
  expect(within(details).getByText("= 3")).toBeInTheDocument();
  await userEvent.click(within(details).getAllByRole("button", { name: "2" })[0]);
  expect(go).toHaveBeenCalledWith("app/main.py", 2);
});

test("ファイルの定義の一覧は、クラスの下にメソッドを入れ子で畳んで出す", async () => {
  vi.spyOn(api, "outline").mockResolvedValue({
    file: "app/main.py",
    module: "app.main",
    defs: [
      { id: "app.main.S", kind: "class", name: "S", line: 1, line_end: 6, parent: "app.main" },
      { id: "app.main.S.run", kind: "function", name: "run", line: 2, line_end: 3, parent: "app.main.S" },
      { id: "app.main.S.__init__", kind: "function", name: "__init__", line: 5, line_end: 6, parent: "app.main.S" },
    ],
    calls: [],
  });
  render(<CodeView mapId="m" file="app/main.py" onGo={() => {}} />);
  const side = await screen.findByRole("complementary", { name: "この関数" });
  const cls = await within(side).findByText(/メソッド 2/);
  const details = cls.closest("details")!;
  expect(details.open).toBe(false);
  await userEvent.click(cls);
  const names = within(details).getAllByRole("button").map((b) => b.textContent);
  expect(names.indexOf("def __init__")).toBeLessThan(names.indexOf("def run"));
});

test("クラスの中にいるときは、メソッドと属性を出す", async () => {
  vi.spyOn(api, "outline").mockResolvedValue({
    file: "app/main.py",
    module: "app.main",
    defs: [{ id: "app.main.S", kind: "class", name: "S", line: 1, line_end: 3, parent: "app.main" }],
    calls: [],
  });
  vi.spyOn(api, "inside").mockResolvedValue({
    kind: "class",
    node: { id: "app.main.S", kind: "class", name: "S", file: "app/main.py", line: 1, line_end: 3 },
    bases: ["Base"],
    methods: [{ id: "app.main.S.__init__", name: "__init__", line: 2, line_end: 3, params: ["db"] }],
    class_vars: [],
    attrs: [{ name: "db", annotation: null, set_in: [{ line: 3, method: "__init__" }], used: [] }],
  });
  const go = vi.fn();
  render(<CodeView mapId="m" file="app/main.py" line={1} onGo={go} />);
  const side = await screen.findByRole("complementary", { name: "この関数" });
  await userEvent.click(await within(side).findByRole("button", { name: "__init__(db)" }));
  expect(go).toHaveBeenCalledWith("app/main.py", 2);
  expect(within(side).getByText(/属性：クラスの属性 0・self の属性 1/)).toBeInTheDocument();
});

test("ソースの上に、フォルダ › ファイル › クラス › メソッド のパンくずを出し、押すと定義の行へ移る", async () => {
  vi.spyOn(api, "outline").mockResolvedValue({
    file: "app/main.py",
    module: "app.main",
    defs: [
      { id: "app.main.S", kind: "class", name: "S", line: 1, line_end: 6, parent: "app.main" },
      { id: "app.main.S.run", kind: "function", name: "run", line: 2, line_end: 3, parent: "app.main.S" },
    ],
    calls: [],
  });
  const go = vi.fn();
  render(<CodeView mapId="m" file="app/main.py" line={3} onGo={go} />);
  const crumbs = await screen.findByRole("navigation", { name: "今いる場所" });
  await within(crumbs).findByRole("button", { name: /run/ });
  const text = crumbs.textContent ?? "";
  expect(text.indexOf("app")).toBeLessThan(text.indexOf("main.py"));
  expect(text.indexOf("main.py")).toBeLessThan(text.indexOf("S"));
  expect(text.indexOf("S")).toBeLessThan(text.indexOf("run"));
  await userEvent.click(within(crumbs).getByRole("button", { name: /S/ }));
  expect(go).toHaveBeenCalledWith("app/main.py", 1);
});

test("ファイルの木は、入れ子の階層ごとに線の入ったリストで出し、開いているファイルに印を付ける", async () => {
  render(<CodeView mapId="m" file="app/main.py" line={2} onGo={() => {}} />);
  const nav = await screen.findByRole("navigation", { name: "ファイル" });
  const cur = await within(nav).findByRole("button", { name: "main.py" });
  expect(cur).toHaveAttribute("aria-current", "true");
  expect(cur.closest("ul")).toHaveClass("nested");
});

test("呼ぶ先は「行の番号｜名前」にそろえ、外のライブラリは小さな印だけ付ける（Issue #165）", async () => {
  vi.spyOn(api, "links").mockResolvedValue({
    node: { id: "app.main.run", kind: "function", name: "run", file: "app/main.py", line: 1, line_end: 2, module: "app.main" },
    callers: [],
    callees: [
      { line: 2, src: "app.main.run", raw: "place", dst: "app.svc.place", status: "resolved", reason: null, kind: "calls", target: null, origin: "program", dst_file: "app/svc.py", dst_line: 5 },
      { line: 3, src: "app.main.run", raw: "len", dst: null, status: "external", reason: null, kind: "calls", target: "builtins.len", origin: "program", dst_file: null, dst_line: null },
    ],
  } as never);
  render(<CodeView mapId="m" file="app/main.py" line={2} onGo={() => {}} />);
  const side = await screen.findByRole("complementary", { name: "この関数" });
  const rows = await within(side).findAllByRole("listitem");
  const callees = rows.filter((r) => r.classList.contains("ref-row"));
  expect(callees).toHaveLength(2);
  expect(callees[0].firstElementChild).toHaveTextContent("2");
  expect(within(callees[1]).getByTitle("外のライブラリ（builtins.len）")).toHaveTextContent("外");
  expect(within(side).queryByText("外のライブラリ")).not.toBeInTheDocument();
});

test("変更の影響を開いた時だけ調べ、候補経路と未解決を分けて呼び出し行へ移る", async () => {
  const impact = vi.spyOn(api, "impact").mockResolvedValue({
    callers: [{ id: "cli.go", depth: 1, paths: [[{ id: "cli.go", file: "cli.py", line: 9, status: "candidate" }]] }],
    entries: [{ node_id: "cli.go", framework: "web", kind: "route", method: "GET", path: "/run" }],
    unresolved: [{ id: "cli.go", file: "cli.py", line: 7 }],
    truncated: true,
  });
  const go = vi.fn();
  render(<CodeView mapId="m" file="app/main.py" line={2} onGo={go} />);
  const open = await screen.findByRole("button", { name: "変更の影響を調べる" });
  expect(impact).not.toHaveBeenCalled();
  await userEvent.click(open);
  expect(impact).toHaveBeenCalledWith("m", "app.main.run");
  expect(await screen.findByText(/GET \/run/)).toBeInTheDocument();
  await userEvent.click(screen.getByText(/GET \/run/));
  expect(screen.getAllByText(/候補/).length).toBeGreaterThan(0);
  expect(screen.getByText(/未解決/)).toBeInTheDocument();
  expect(screen.getByText(/上限/)).toBeInTheDocument();
  await userEvent.click(screen.getAllByRole("button", { name: /cli.py:9/ })[0]);
  expect(go).toHaveBeenCalledWith("cli.py", 9);
});

test("new の直後に呼ぶ TS のメソッドから定義へ移る", async () => {
  const go = vi.fn();
  const file = "app.tsx";
  vi.mocked(api.source).mockResolvedValue({ file, start: 1, end: 1, total: 1, lines: ["new View().render()"] });
  vi.mocked(api.outline).mockResolvedValue({
    file, module: "ts:app.tsx", defs: [],
    calls: [{ line: 1, src: "ts:app.tsx", raw: "new View().render", dst: "ts:view.ts.View.render", status: "resolved", reason: null, kind: "calls", target: null, origin: "program", dst_file: "view.ts", dst_line: 3 }],
  });
  render(<CodeView mapId="m" file={file} onGo={go} />);
  await userEvent.click(await screen.findByRole("link", { name: "render" }));
  expect(go).toHaveBeenCalledWith("view.ts", 3);
});

test("3000 行を超える根拠へ直接移動する", async () => {
  render(<CodeView mapId="m" file="app/main.py" line={3501} onGo={vi.fn()} />);
  expect(api.source).toHaveBeenCalledWith("m", "app/main.py", 3001);
});

test("Go のメソッドから定義へ移る", async () => {
  const go = vi.fn();
  const file = "app.go";
  vi.mocked(api.source).mockResolvedValue({ file, start: 1, end: 1, total: 1, lines: ["View{}.render()"] });
  vi.mocked(api.outline).mockResolvedValue({
    file, module: "go:app.go", defs: [],
    calls: [{ line: 1, src: "go:app.go", raw: "View{}.render", dst: "go:view.go.View.render", status: "resolved", reason: null, kind: "calls", target: null, origin: "program", dst_file: "view.go", dst_line: 3 }],
  });
  render(<CodeView mapId="m" file={file} onGo={go} />);
  await userEvent.click(await screen.findByRole("link", { name: "render" }));
  expect(go).toHaveBeenCalledWith("view.go", 3);
});

test("Rust の長いファイルの根拠行から関連関数の定義へ移る", async () => {
  const go = vi.fn();
  const file = "app.rs";
  vi.mocked(api.source).mockResolvedValue({ file, start: 3001, end: 3001, total: 3001, lines: ["View::render()"] });
  vi.mocked(api.outline).mockResolvedValue({
    file, module: "rust:app.rs", defs: [],
    calls: [{ line: 3001, src: "rust:app.rs", raw: "View::render", dst: "rust:view.rs.View.render", status: "resolved", reason: null, kind: "calls", target: null, origin: "program", dst_file: "view.rs", dst_line: 3 }],
  });
  render(<CodeView mapId="m" file={file} line={3001} onGo={go} />);
  expect(api.source).toHaveBeenCalledWith("m", file, 3001);
  await userEvent.click(await screen.findByRole("link", { name: "render" }));
  expect(go).toHaveBeenCalledWith("view.rs", 3);
});
