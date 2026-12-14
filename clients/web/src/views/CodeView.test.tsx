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
