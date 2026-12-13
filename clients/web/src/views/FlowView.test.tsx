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
  await userEvent.click(screen.getByRole("button", { name: /段 1/ }));
  expect(zooms).toEqual([1]);
  rerender(<FlowView mapId="m" entry="app.api.r" zoom={1} onZoom={() => {}} onPick={() => {}} />);
  expect(await screen.findByText(/経由 api.helper/)).toBeInTheDocument();
  expect(spy).toHaveBeenLastCalledWith("m", "app.api.r", { zoom: 1, external: false });
});

test("段 3 はまだ押せない", async () => {
  vi.spyOn(api, "flow").mockResolvedValue(flow(2));
  render(<FlowView mapId="m" entry="app.api.r" zoom={2} onZoom={() => {}} onPick={() => {}} />);
  expect(await screen.findByRole("button", { name: /段 3/ })).toBeDisabled();
});

test("流れの木は、呼ぶ元の下に呼ぶ順の番号を付け、名前で定義を開ける", async () => {
  vi.spyOn(api, "flow").mockResolvedValue(flow(2));
  const open = vi.fn();
  render(<FlowView mapId="m" entry="app.api.r" zoom={2} onZoom={() => {}} onPick={() => {}} onSource={open} />);
  expect(await screen.findByText("1")).toHaveClass("call-no");
  expect(screen.getByText(/r の 3 行目で呼ぶ/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "crud.c" }));
  expect(open).toHaveBeenCalledWith("a.py", 1);
});
