import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api } from "../api";
import { GuideView } from "./GuideView";

beforeEach(() => {
  localStorage.clear();
  vi.spyOn(api, "tree").mockResolvedValue({
    items: [
      { path: "app/", depth: 0, files: 1, functions: 2, classes: 0, all_files: 3, all_functions: 9, layer: "api" },
      { path: "app/services/", depth: 1, files: 2, functions: 7, classes: 1, all_files: 2, all_functions: 7, layer: "service" },
    ],
  });
  vi.spyOn(api, "layers").mockResolvedValue({
    layers: [{ id: "service", title: "サービス", role: "業務の手順", rank: 2, modules: ["app.services.a"], by: "program" }],
    violations: [],
  });
});

test("ガイドは問いを出さず、ねらい・やり方と地図の事実を初めから見せる", async () => {
  render(<GuideView mapId="m" onOpen={() => {}} />);
  expect(await screen.findByTitle("app/services/")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: /構造からアーキテクチャを推測する/ })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "やり方" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "気付くとよいこと" })).toBeInTheDocument();
  expect(await screen.findByText(/業務の手順/)).toBeInTheDocument();
  expect(screen.queryByLabelText(/あなたの予想/)).not.toBeInTheDocument();
  expect(screen.queryByText(/答えた問い/)).not.toBeInTheDocument();
});

test("問題モードは、書くまで地図の答えを伏せ、書いたものを残す", async () => {
  render(<GuideView mapId="m" quiz onOpen={() => {}} />);
  expect(await screen.findByTitle("app/services/")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "問題モード" })).toBeInTheDocument();
  expect(screen.queryByText("業務の手順")).not.toBeInTheDocument();
  const reveal = screen.getByRole("button", { name: "答えと比べる" });
  expect(reveal).toBeDisabled();
  await userEvent.type(screen.getByLabelText(/あなたの予想/), "services が業務の中身");
  await userEvent.click(reveal);
  expect(await screen.findByText(/業務の手順/)).toBeInTheDocument();
  await waitFor(() =>
    expect(api.putProgress).toHaveBeenLastCalledWith("m", "guide", expect.objectContaining({ answers: { arch: "services が業務の中身" } })),
  );
});

test("段を移れる", async () => {
  vi.spyOn(api, "roadmap").mockResolvedValue({ functions: 1, reachable: 1, covered: 1, steps: [] });
  render(<GuideView mapId="m" quiz onOpen={() => {}} />);
  await screen.findByTitle("app/services/");
  expect(screen.getByText(/答えた問い 0/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /2 責務/ }));
  expect(screen.getByRole("heading", { name: /モジュールの責務を言葉にする/ })).toBeInTheDocument();
});

test("段 4 は、届く関数のうち見た数を出す", async () => {
  localStorage.setItem("tansaku:guide:m", JSON.stringify({ step: 4, answers: {}, revealed: [], entry: "app.api.r", trail: { "app.api.r": [{ file: "a.py", line: 3 }] } }));
  const node = (id: string, line: number, line_end: number) => ({ id, kind: "function", name: id, file: "a.py", line, line_end });
  vi.spyOn(api, "flow").mockResolvedValue({
    entry: node("app.api.r", 1, 5),
    zoom: 2,
    hidden: 0,
    collapsed: {},
    rows: [],
    nodes: { "app.api.r": node("app.api.r", 1, 5), "app.crud.c": node("app.crud.c", 10, 12) },
  });
  vi.spyOn(api, "source").mockResolvedValue({ file: "a.py", start: 1, end: 1, total: 1, lines: ["x"] });
  render(<GuideView mapId="m" onOpen={() => {}} />);
  expect(await screen.findByText("届く関数 2 のうち 1 を見た")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "たどった道" })).toBeInTheDocument();
});

test("段ごとに、どの研究に基づくかを出す", async () => {
  render(<GuideView mapId="m" onOpen={() => {}} />);
  await screen.findByTitle("app/services/");
  await userEvent.click(screen.getByText("このステップの根拠（研究）"));
  expect(screen.getByText(/Brooks/)).toBeInTheDocument();
  expect(screen.getByText(/Murphy/)).toBeInTheDocument();
});

test("記録はサーバーから読む", async () => {
  vi.spyOn(api, "progress").mockResolvedValue({ items: { guide: { step: 2, answers: {}, revealed: [] } }, updated_at: {} });
  render(<GuideView mapId="m" onOpen={() => {}} />);
  expect(await screen.findByRole("heading", { name: /モジュールの責務を言葉にする/ })).toBeInTheDocument();
});

const ins = {
  consent: true,
  status: "done" as const,
  progress: { done: 2, total: 2 },
  error: null,
  overview: { purpose: "注文を受けて保存する API", how_to_read: "routes から読む", start_at: ["app.api"], unverified: [], origin: "llm" as const },
  modules: {},
  features: {},
  dropped: 0,
  omitted: 0,
  source_sent: true,
};

test("ガイドの段 1 に、AI のあらましを印つきで出す", async () => {
  vi.spyOn(api, "insights").mockResolvedValue(ins);
  render(<GuideView mapId="m" onOpen={() => {}} />);
  expect(await screen.findByText("注文を受けて保存する API")).toBeInTheDocument();
  expect(screen.getAllByText("ポイント").length).toBeGreaterThan(0);
});

test("問題モードでは AI の解説を出さない", async () => {
  const get = vi.spyOn(api, "insights").mockResolvedValue(ins);
  render(<GuideView mapId="m" quiz onOpen={() => {}} />);
  await screen.findByTitle("app/services/");
  expect(screen.queryByText("注文を受けて保存する API")).not.toBeInTheDocument();
  expect(get).not.toHaveBeenCalled();
});

test("段の説明と右の材料の間の幅を変えられる", async () => {
  render(<GuideView mapId="m" onOpen={() => {}} />);
  await screen.findByTitle("app/services/");
  expect(screen.getByRole("separator", { name: "ステップの説明の幅" })).toBeInTheDocument();
});

test("問題モードの説明に、もう無い画面の名前（ガイド）を使わない（Issue #170）", async () => {
  render(<GuideView mapId="m" quiz onOpen={() => {}} />);
  expect(await screen.findByRole("heading", { name: "問題モード" })).toBeInTheDocument();
  expect(screen.queryByText(/ガイドと同じ/)).not.toBeInTheDocument();
});

test("モジュールの札では未知の層はそのまま、空の層は空欄で出す", async () => {
  const item = { order: 1, node_id: "app.m", label: "m", file: "m.py", line: 1, metrics: {}, target: null };
  vi.spyOn(api, "roadmap").mockResolvedValue({
    functions: 1, reachable: 1, covered: 1,
    steps: [{ id: "core", order: 1, title: "", why: "", how: "", items: [item], omitted: 0 }],
  });
  vi.spyOn(api, "module").mockResolvedValue({
    id: "app.m", file: "m.py", line_end: 1, layer: "api", defs: [], entries: [], externals: [], used_by: [],
    uses: [{ module: "app.x", layer: "custom", edges: 1 }, { module: "app.y", layer: "", edges: 1 }],
  });
  vi.spyOn(api, "source").mockResolvedValue({ file: "m.py", start: 1, end: 1, total: 1, lines: ["pass"] });
  render(<GuideView mapId="m" onOpen={() => {}} />);
  await screen.findByTitle("app/services/");
  await userEvent.click(screen.getByRole("button", { name: /2 責務/ }));
  expect(await screen.findByText(/app.x（custom）、app.y（）/)).toBeInTheDocument();
  expect(screen.getByText("API（受け口）")).toBeInTheDocument();
});
