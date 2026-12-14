import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api, type FlowView as Flow } from "../api";
import { FlowView } from "./FlowView";

const node = (id: string) => ({ id, kind: "function", name: id, file: "a.py", line: 1, line_end: 2 });

function flow(zoom: number): Flow {
  return {
    entry: node("app.api.r"),
    zoom,
    hidden: 3,
    collapsed: zoom === 2 ? { external: 2 } : {},
    rows: [
      { depth: 1, src: "app.api.r", via: zoom === 1 ? "app.api.helper" : null, dst: "app.crud.c", kind: "calls", status: "resolved", reason: null, raw: null, line: 3, origin: "program", confidence: null },
    ],
    nodes: { "app.api.r": node("app.api.r"), "app.crud.c": node("app.crud.c"), "app.api.helper": node("app.api.helper") },
  };
}

test("段を選ぶと、その段でサーバーに聞き直す", async () => {
  const spy = vi.spyOn(api, "flow").mockImplementation(async (_m, _e, o) => flow(o?.zoom ?? 2));
  const zooms: number[] = [];
  const { rerender } = render(<FlowView mapId="m" entry="app.api.r" zoom={2} onZoom={(z) => zooms.push(z)} onPick={() => {}} />);
  expect(await screen.findByText(/外の呼び出し 2 を開く/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /レベル 1/ }));
  expect(zooms).toEqual([1]);
  rerender(<FlowView mapId="m" entry="app.api.r" zoom={1} onZoom={() => {}} onPick={() => {}} />);
  expect(await screen.findByText(/経由 api.helper/)).toBeInTheDocument();
  expect(spy).toHaveBeenLastCalledWith("m", "app.api.r", { zoom: 1, external: false });
});

test("段 3 はまだ押せない", async () => {
  vi.spyOn(api, "flow").mockResolvedValue(flow(2));
  render(<FlowView mapId="m" entry="app.api.r" zoom={2} onZoom={() => {}} onPick={() => {}} />);
  expect(await screen.findByRole("button", { name: /レベル 3/ })).toBeDisabled();
});

test("流れの木は、呼ぶ元の下に呼ぶ順の番号を付け、名前で定義を開ける", async () => {
  vi.spyOn(api, "flow").mockResolvedValue(flow(2));
  const open = vi.fn();
  render(<FlowView mapId="m" entry="app.api.r" zoom={2} onZoom={() => {}} onPick={() => {}} onSource={open} />);
  expect(await screen.findByText("1")).toHaveClass("call-no");
  expect(screen.getByRole("button", { name: /r の 3 行目で呼ぶ/ })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "crud.c" }));
  expect(open).toHaveBeenCalledWith("a.py", 1);
});

function deep(): Flow {
  const r = (src: string, dst: string, line: number) => ({ depth: 1, src, via: null, dst, kind: "calls", status: "resolved", reason: null, raw: null, line, origin: "program", confidence: null });
  return {
    entry: node("app.api.r"),
    zoom: 2,
    hidden: 0,
    collapsed: {},
    rows: [r("app.api.r", "app.svc.a", 3), r("app.svc.a", "app.crud.b", 5), r("app.crud.b", "app.db.c", 7)],
    nodes: { "app.api.r": node("app.api.r"), "app.svc.a": node("app.svc.a"), "app.crud.b": node("app.crud.b"), "app.db.c": node("app.db.c") },
  };
}

test("何が分かるページかを 1 文で言う", async () => {
  vi.spyOn(api, "flow").mockResolvedValue(deep());
  render(<FlowView mapId="m" entry="app.api.r" zoom={2} onZoom={() => {}} onPick={() => {}} />);
  expect((await screen.findByText(/木でたどります/)).textContent).toMatch(/この入口から、何がどの順で呼ばれるか/);
});

test("木は入口から 1 段だけ開いておき、畳んだところは押すと開く", async () => {
  vi.spyOn(api, "flow").mockResolvedValue(deep());
  render(<FlowView mapId="m" entry="app.api.r" zoom={2} onZoom={() => {}} onPick={() => {}} />);
  expect(await screen.findByText("svc.a")).toBeInTheDocument();
  expect(screen.queryByText("crud.b")).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /svc\.a の中を開く/ }));
  expect(screen.getByText("crud.b")).toBeInTheDocument();
  expect(screen.queryByText("db.c")).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "すべて開く" }));
  expect(screen.getByText("db.c")).toBeInTheDocument();
});

test("入口を変えるで、一覧に戻る", async () => {
  vi.spyOn(api, "flow").mockResolvedValue(deep());
  const clear = vi.fn();
  render(<FlowView mapId="m" entry="app.api.r" zoom={2} onZoom={() => {}} onPick={() => {}} onClear={clear} />);
  await userEvent.click(await screen.findByRole("button", { name: "入口を変える" }));
  expect(clear).toHaveBeenCalled();
});

test("流れの木の「呼ぶ」などの言葉に、説明が付いている", async () => {
  vi.spyOn(api, "flow").mockResolvedValue(flow(2));
  render(<FlowView mapId="m" entry="app.api.r" zoom={2} onZoom={() => {}} onPick={() => {}} />);
  const kind = await screen.findByRole("button", { name: "呼ぶ" });
  expect(kind.getAttribute("title")).toMatch(/関数/);
  expect(screen.getByText(/このページの言葉/)).toBeInTheDocument();
});

test("畳んだ行は、すぐ下で呼ぶ数を言葉で出し、全部の行の数は出さない（Issue #172）", async () => {
  const r = (src: string, dst: string, line: number) => ({ depth: 1, src, via: null, dst, kind: "calls", status: "resolved", reason: null, raw: null, line, origin: "program", confidence: null });
  const f = deep();
  f.rows = [r("app.api.r", "app.svc.a", 3), r("app.svc.a", "app.crud.b", 5), r("app.crud.b", "app.db.c", 7), r("app.svc.a", "app.db.c", 6)];
  vi.spyOn(api, "flow").mockResolvedValue(f);
  render(<FlowView mapId="m" entry="app.api.r" zoom={2} onZoom={() => {}} onPick={() => {}} />);
  const more = await screen.findByRole("button", { name: "中で 2 つ呼ぶ" });
  expect(screen.getByRole("button", { name: /svc\.a の中を開く/ }).textContent).toBe("▸");
  await userEvent.click(more);
  expect(screen.getByText("crud.b")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "中で 2 つ呼ぶ" })).not.toBeInTheDocument();
});

test("結べない理由は短い言葉で出し、詳しい説明は手を当てると出る（Issue #172）", async () => {
  const f = flow(2);
  f.rows = [{ depth: 1, src: "app.api.r", via: null, dst: null, kind: "calls", status: "unresolved", reason: "attribute", raw: "c.isspace", line: 4, origin: "program", confidence: null }];
  vi.spyOn(api, "flow").mockResolvedValue(f);
  render(<FlowView mapId="m" entry="app.api.r" zoom={2} onZoom={() => {}} onPick={() => {}} />);
  const why = await screen.findByText("型が分からない");
  expect(why).toHaveAttribute("title", expect.stringMatching(/オブジェクトの型が分からなかった/));
  expect(screen.queryByText(/attribute/)).not.toBeInTheDocument();
});
