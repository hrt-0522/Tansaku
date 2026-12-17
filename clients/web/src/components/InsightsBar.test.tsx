import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api, type Insights } from "../api";
import { AiNote, InsightsBar, useInsights } from "./InsightsBar";

const base: Insights = {
  consent: null,
  status: "idle",
  progress: { done: 0, total: 3 },
  error: null,
  overview: null,
  modules: {},
  features: {},
  dropped: 0,
  omitted: 0,
  source_sent: false,
};

function Harness({ onSettings = () => {} }: { onSettings?: () => void }) {
  const ins = useInsights("m");
  return <InsightsBar mapId="m" state={ins} onSettings={onSettings} />;
}

test("許可が決まっていなければ、一度だけ聞き、選んだものを送る", async () => {
  vi.spyOn(api, "insights").mockResolvedValue(base);
  const put = vi.spyOn(api, "insightsConsent").mockResolvedValue({ ...base, consent: false, status: "running" });
  render(<Harness />);
  await userEvent.click(await screen.findByRole("button", { name: /名前とつながりだけで作る/ }));
  expect(put).toHaveBeenCalledWith("m", false, "claude");
  expect(await screen.findByText(/解説を作っています/)).toBeInTheDocument();
});

test("作っている間は進み具合を出し、数秒おきに読み直す", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const get = vi
    .spyOn(api, "insights")
    .mockResolvedValueOnce({ ...base, consent: true, status: "running", progress: { done: 1, total: 3 } })
    .mockResolvedValue({ ...base, consent: true, status: "done", progress: { done: 3, total: 3 } });
  render(<Harness />);
  expect(await screen.findByText(/1 \/ 3/)).toBeInTheDocument();
  await act(async () => {
    await vi.advanceTimersByTimeAsync(4000);
  });
  expect(get).toHaveBeenCalledTimes(2);
  expect(screen.queryByText(/解説を作っています/)).not.toBeInTheDocument();
  vi.useRealTimers();
});

test("認証が無くて作れないときは、設定への道を出す", async () => {
  vi.spyOn(api, "insights").mockResolvedValue({ ...base, consent: true, status: "idle" });
  vi.spyOn(api, "llm").mockResolvedValue({ configured: false, kind: null, last4: null });
  const settings = vi.fn();
  render(<Harness onSettings={settings} />);
  await userEvent.click(await screen.findByRole("button", { name: "設定を開く" }));
  expect(settings).toHaveBeenCalled();
});

test("AI の解説には印を付け、確かめられなかった名前を出す", () => {
  render(
    <AiNote title="あらまし" unverified={["app.nope"]}>
      <p>中身</p>
    </AiNote>,
  );
  expect(screen.getByText("ポイント")).toHaveClass("pill", "point");
  expect(screen.queryByText(/書き違い/)).not.toBeInTheDocument();
  expect(screen.getByText(/app.nope/)).toBeInTheDocument();
});

const STEPS: Insights["steps"] = [
  { id: "consent", label: "許可と鍵を確かめる", status: "done", note: "地図の情報だけを送ります", done: null, total: null },
  { id: "plan", label: "読むモジュールと順番を決め、材料を作る", status: "done", note: "12 個を読みます", done: null, total: null },
  { id: "modules", label: "Claude がモジュールを 6 個ずつ解説する", status: "running", note: "1 / 2 回目の頼み", done: 0, total: 12 },
  { id: "verify", label: "答えを地図と照らす", status: "waiting", note: null, done: null, total: null },
  { id: "overview", label: "全体像と機能の名前を書く", status: "waiting", note: null, done: null, total: null },
  { id: "save", label: "保存してガイドに出す", status: "waiting", note: null, done: null, total: null },
];

test("作っている間、バーの下を開くと、どの手順をやっているかが見える", async () => {
  vi.spyOn(api, "insights").mockResolvedValue({ ...base, consent: false, status: "running", steps: STEPS });
  render(<Harness />);
  const toggle = await screen.findByText(/いまの手順：Claude がモジュールを 6 個ずつ解説する/);
  await userEvent.click(toggle);
  const items = screen.getAllByRole("listitem");
  expect(items).toHaveLength(6);
  expect(items[0]).toHaveTextContent("済");
  expect(items[2]).toHaveTextContent("実行中");
  expect(items[2]).toHaveTextContent("0 / 12");
  expect(items[2]).toHaveTextContent("1 / 2 回目の頼み");
  expect(items[5]).toHaveTextContent("待ち");
});

test("失敗したときも、どの手順で止まったかを開いて見られる", async () => {
  const failed = STEPS.map((s) => (s.id === "modules" ? { ...s, status: "failed" as const } : s));
  vi.spyOn(api, "insights").mockResolvedValue({ ...base, consent: false, status: "failed", error: "x", steps: failed });
  render(<Harness />);
  await userEvent.click(await screen.findByText(/止まった手順：Claude がモジュール/));
  expect(screen.getAllByRole("listitem")[2]).toHaveTextContent("失敗");
});

test("解説を作るかの問いは短く、送るものの違いは畳んでおく（Issue #161）", async () => {
  vi.spyOn(api, "insights").mockResolvedValue({ ...base, consent: null } as never);
  const { container } = render(<Harness />);
  await screen.findByRole("button", { name: /名前とつながりだけで作る/ });
  const d = container.querySelector(".insights-bar.ask details");
  expect(d).not.toBeNull();
  expect(d?.hasAttribute("open")).toBe(false);
});

test("章の文が途中までなら、何章できたかを出し、続きを作れる（Issue #177）", async () => {
  vi.spyOn(api, "insights").mockResolvedValue({
    ...base,
    consent: true,
    status: "partial",
    chapters: { done: 16, total: 40 },
  });
  const start = vi
    .spyOn(api, "startInsights")
    .mockResolvedValue({ ...base, consent: true, status: "running", progress: { done: 1, total: 3 } });
  render(<Harness />);
  expect(await screen.findByText(/40 章のうち 16 章/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "続きを作る" }));
  expect(start).toHaveBeenCalledWith("m", "claude");
  expect(await screen.findByText(/解説を作っています/)).toBeInTheDocument();
});

test("Codex のソース送信許可を OpenAI 宛てと示し、送信先を固定する", async () => {
  vi.spyOn(api, "insights").mockResolvedValue({ ...base, provider: "codex" });
  const put = vi.spyOn(api, "insightsConsent").mockResolvedValue({ ...base, provider: "codex", consent: true });
  render(<Harness />);
  expect(await screen.findByText(/Codex（OpenAI）に作らせますか/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "中身も読ませて作る" }));
  expect(put).toHaveBeenCalledWith("m", true, "codex");
});
