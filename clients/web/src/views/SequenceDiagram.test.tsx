import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api, type FlowRow, type FlowView as Flow } from "../api";
import { FlowView } from "./FlowView";

function call(src: string, dst: string | null, line: number, status = "resolved"): FlowRow {
  return { src, dst, line, status, depth: 1, kind: "calls", raw: "unknown", reason: null, origin: "program", confidence: null };
}

async function show(rows: FlowRow[], zoom: 1 | 2 = 2) {
  const node = (id: string) => ({ id, name: id, kind: "function", file: id + ".py", line: 1, line_end: 20 });
  const flow: Flow = { entry: node("start"), rows, zoom: 2, hidden: 2, collapsed: { external: 2 },
    nodes: { start: node("start"), sub: node("sub") } };
  vi.spyOn(api, "flow").mockImplementation(async (_, __, opts) => ({ ...flow, zoom: opts?.zoom ?? 2 }));
  const open = vi.fn();
  render(<FlowView mapId="m" entry="start" zoom={zoom} onZoom={vi.fn()} onPick={vi.fn()} onSource={open} />);
  await userEvent.click(await screen.findByRole("button", { name: "シーケンス図" }));
  await screen.findByText(/ソース順の推定/);
  return open;
}

test("呼び出しだけを入口から行順にたどり、経路上の再帰と展開済みを分ける", async () => {
  await show([call("start", null, 9, "unresolved"), call("start", "sub", 3, "candidate"),
    call("sub", "start", 2), call("start", "sub", 5), { ...call("start", "ignore", 4), kind: "references" }]);
  const steps = screen.getAllByRole("listitem").map(li => li.textContent);
  expect(steps).toHaveLength(4);
  expect(steps[0]).toContain("分岐候補");
  expect(steps[1]).toContain("再帰");
  expect(steps[2]).toContain("展開済みのため省略");
  expect(steps[3]).toMatch(/未解決.*unknown/);
  expect(screen.getByText(/外の呼び出し 2 件を省略/)).toBeInTheDocument();
});

test("関数レベルで定義と呼び出し行を開き、元のレベルの木へ戻る", async () => {
  const open = await show([call("start", "sub", 7)], 1);
  expect(api.flow).toHaveBeenLastCalledWith("m", "start", { zoom: 2, external: false });
  await userEvent.click(await screen.findByRole("button", { name: "sub" }));
  expect(open).toHaveBeenCalledWith("sub.py", 1);
  await userEvent.click(screen.getByRole("button", { name: "7 行目" }));
  expect(open).toHaveBeenLastCalledWith("start.py", 7);
  await userEvent.click(screen.getByRole("button", { name: "処理フローに戻る" }));
  expect(await screen.findByText("すべて開く")).toBeInTheDocument();
  expect(api.flow).toHaveBeenLastCalledWith("m", "start", { zoom: 1, external: false });
});

test("長い名前を残し、大きな図は続きに進める", async () => {
  const id = "long_".repeat(40);
  await show(Array.from({ length: 21 }, (_, i) => call("start", id, i + 1)));
  expect(screen.getAllByText(id).length).toBeGreaterThan(0);
  expect(screen.getAllByRole("listitem")).toHaveLength(20);
  await userEvent.click(screen.getByRole("button", { name: "次へ" }));
  expect(screen.getByText("21 行目")).toBeInTheDocument();
});

test("呼び出しがない入口も説明する", async () => {
  await show([]);
  expect(screen.getByText(/表示できる呼び出しはありません/)).toBeInTheDocument();
});
