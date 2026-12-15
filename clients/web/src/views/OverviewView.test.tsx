import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api, type Insights } from "../api";
import { OverviewView } from "./OverviewView";

const graph = {
  layers: [
    { id: "api", title: "API（受け口）", rank: 0, modules: 3 },
    { id: "service", title: "処理", rank: 2, modules: 5 },
  ],
  edges: [{ src: "api", dst: "service", direction: "down" as const, count: 7, examples: [] }],
};

const withAi: Insights = {
  consent: false,
  status: "done",
  progress: { done: 3, total: 3 },
  error: null,
  overview: {
    purpose: "小さな Web API です。",
    how_to_read: "受け口から処理へ順にたどります。",
    start_at: ["app.api.users.create"],
    unverified: [],
    origin: "llm",
  },
  modules: {},
  features: {},
  dropped: 0,
  omitted: 0,
  source_sent: false,
};

beforeEach(() => {
  vi.spyOn(api, "layerGraph").mockResolvedValue(graph as never);
});

test("何のためのものか・全体の形（層の図）・おすすめの読み方を、上から出す", async () => {
  vi.spyOn(api, "insights").mockResolvedValue(withAi);
  render(<OverviewView mapId="m" onOpen={() => {}} />);
  expect(await screen.findByText("小さな Web API です。")).toBeInTheDocument();
  const heads = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent ?? "");
  expect(heads[0]).toMatch(/何のためのもの/);
  expect(heads[1]).toMatch(/全体の形/);
  expect(heads[2]).toMatch(/おすすめの読み方/);
  expect(await screen.findByRole("img", { name: "層の依存の図" })).toBeInTheDocument();
  expect(screen.getAllByLabelText("AI の解説").length).toBeGreaterThan(0);
});

test("AI のすすめる入口を押すと、その流れを開く。ガイドへも進める", async () => {
  vi.spyOn(api, "insights").mockResolvedValue(withAi);
  const open = vi.fn();
  render(<OverviewView mapId="m" onOpen={open} />);
  await userEvent.click(await screen.findByRole("button", { name: /users\.create/ }));
  expect(open).toHaveBeenCalledWith("flow", "app.api.users.create");
  await userEvent.click(screen.getByRole("button", { name: /第 0 章から読む/ }));
  expect(open).toHaveBeenCalledWith("guide");
});

test("AI の説明がまだ無ければ、そう言い、図はプログラムの分だけ出す", async () => {
  render(<OverviewView mapId="m" onOpen={() => {}} />);
  expect(await screen.findByText(/AI の説明はまだありません/)).toBeInTheDocument();
  expect(await screen.findByRole("img", { name: "層の依存の図" })).toBeInTheDocument();
});

const intro = {
  id: "intro",
  order: 0,
  kind: "intro" as const,
  title: "これは何か",
  part: null,
  entry: null,
  metrics: {},
  steps: [],
  items: [],
  ai: {
    unverified: [],
    origin: "llm" as const,
    product: { purpose: "ユーザーを登録する Web API です。", problem: "登録の手順をそろえます。", users: "サービスの開発者です。" },
    use_cases: [{ title: "ユーザー登録機能", story: "名前とメールを送ると登録されます。", entry: "app.api.users.register", chapter: "f-register" }],
    stack: [{ name: "FastAPI", role: "Web の受け口" }],
  },
};

test("① は教科書の第 0 章の解説で、目的・解決する課題・使う人と、主な使い方を出す（Issue #159）", async () => {
  vi.spyOn(api, "insights").mockResolvedValue(withAi);
  vi.spyOn(api, "chapter").mockResolvedValue(intro as never);
  const open = vi.fn();
  const chapter = vi.fn();
  render(<OverviewView mapId="m" onOpen={open} onChapter={chapter} />);
  expect(await screen.findByText("ユーザーを登録する Web API です。")).toBeInTheDocument();
  expect(screen.getByText("目的")).toBeInTheDocument();
  expect(screen.getByText("解決する課題")).toBeInTheDocument();
  expect(screen.getByText("使う人")).toBeInTheDocument();
  expect(screen.getByText("FastAPI")).toBeInTheDocument();
  expect(screen.queryByText("小さな Web API です。")).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /ユーザー登録機能/ }));
  expect(chapter).toHaveBeenCalledWith("f-register");
  await userEvent.click(screen.getByRole("button", { name: /第 0 章から読む/ }));
  expect(chapter).toHaveBeenCalledWith("intro");
});
