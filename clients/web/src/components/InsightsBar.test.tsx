import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api, ApiError, type InsightConcurrency, type Insights } from "../api";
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

const chapters = { id: "chapters", label: "章ごとの説明", status: "running" as const, note: null, done: 4, total: 114 };
const running: Insights = {
  ...base, consent: true, status: "running", progress: { done: 60, total: 61 },
  steps: [...STEPS.slice(0, 5).map((s) => ({ ...s, status: "done" as const })), chapters, STEPS[5]],
};

test("全体と現在の章を別々に示し、3 秒後も手順を開いたまま両方の章数を更新する", async () => {
  vi.useFakeTimers();
  try {
    vi.spyOn(api, "insights").mockResolvedValueOnce(running).mockResolvedValue({
      ...running, steps: running.steps?.map((s) => s.id === "chapters" ? { ...s, done: 5 } : s),
    });
    const { container } = await act(async () => render(<Harness />));
    const summary = container.querySelector("summary")!;
    expect(summary).toHaveTextContent("ステップ6 / 7");
    expect(summary).toHaveTextContent("章ごとの説明");
    expect(summary).toHaveTextContent("4 / 114 章");
    expect(screen.getByRole("progressbar", { name: "解説全体の進捗" })).toMatchObject({ value: 60, max: 61 });
    expect(within(summary).getByRole("progressbar", { name: /ステップ6.*章ごとの説明/ })).toMatchObject({ value: 4, max: 114 });
    summary.click();
    const rows = screen.getAllByRole("listitem");
    expect(rows).toHaveLength(7);
    rows.forEach((row, i) => {
      expect(row).toHaveTextContent(`ステップ${i + 1}`);
      expect(within(row).getByRole("progressbar")).toHaveAccessibleName(new RegExp(`ステップ${i + 1}`));
    });
    expect(within(rows[0]).getByRole("progressbar")).toHaveProperty("position", 1);
    expect(within(rows[6]).getByRole("progressbar")).toHaveProperty("position", 0);
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(container.querySelector("details")).toHaveAttribute("open");
    expect(summary).toHaveTextContent("5 / 114 章");
    expect(within(rows[5]).getByRole("progressbar")).toMatchObject({ value: 5, max: 114 });

    vi.mocked(api.insights).mockResolvedValue({
      ...running, status: "failed",
      steps: running.steps?.map((s) => s.id === "chapters" ? { ...s, status: "failed", done: 5 } : s),
    });
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(container.querySelector("details")).toHaveAttribute("open");
    expect(within(summary).getByRole("progressbar")).toMatchObject({ value: 5, max: 114 });
    expect(screen.getByRole("button", { name: "作り直す" })).toBeEnabled();
  } finally {
    vi.useRealTimers();
  }
});

test.each([null, 0])("総数 %s の実行中は不定、失敗時は件数を残して止める", (total) => {
  const step = { ...chapters, total };
  const bar = (data: Insights) => <InsightsBar mapId="m" state={{ data, set: vi.fn(), reload: vi.fn() }} onSettings={vi.fn()} />;
  const { container, rerender } = render(bar({ ...running, steps: [step] }));
  const summary = container.querySelector("summary")!;
  expect(summary).toHaveTextContent("ステップ1 / 1");
  expect(summary.querySelector("progress")).not.toHaveAttribute("value");
  rerender(bar({ ...running, steps: [{ ...step, status: "failed" }, STEPS[5]] }));
  expect(summary).toHaveTextContent("止まった手順");
  expect(summary).toHaveTextContent("4 章");
  expect(summary.querySelector("progress:indeterminate")).toBeNull();
  summary.click();
  expect(screen.getAllByRole("listitem")[1]).toHaveTextContent("待ち");
});

test("全体の進捗も手順も届かないときは全体だけを不定表示する", async () => {
  // API の型では必須の progress が応答から欠けた場合も描画できる。
  const missing = { ...base, status: "running", consent: true, progress: undefined };
  vi.spyOn(api, "insights").mockResolvedValue(missing as unknown as Insights);
  const { container } = render(<Harness />);
  const bar = await screen.findByRole("progressbar", { name: "解説全体の進捗" });
  expect(bar).not.toHaveAttribute("value");
  expect(container.querySelector("details")).toBeNull();
});

const long = { id: "f2", title: "注文の登録", done: 7, total: 18 };
const short = { id: "f3", title: "一覧", done: 0, total: 1 };

function withParts(...active_chapters: (typeof long)[]): Insights {
  return {
    ...running,
    steps: running.steps?.map((step) =>
      step.id === "chapters" ? { ...step, done: 114 - active_chapters.length, active_chapters } : step,
    ),
  };
}

test("章数を保ち、並行する同名の章を ID で区別し、順序が変わっても各バーを更新する", () => {
  const other = { ...long, id: "f4", done: 0, total: 5 };
  const bar = (data: Insights) => <InsightsBar mapId="m" state={{ data, set: vi.fn(), reload: vi.fn() }} onSettings={vi.fn()} />;
  const { container, rerender } = render(bar(withParts(long)));
  const summary = container.querySelector("summary")!;
  expect(summary).toHaveTextContent("113 / 114 章");
  expect(summary).toHaveTextContent("7 / 18 パート完了");
  rerender(bar(withParts(long, other, short)));
  expect(summary).not.toHaveTextContent("一覧");
  const first = screen.getByRole("progressbar", { name: /注文の登録.*f2.*パート/ });
  expect(first).toMatchObject({ value: 7, max: 18 });
  expect(first).toHaveAttribute("aria-valuetext", "7 / 18 パート完了");
  expect(screen.getByRole("progressbar", { name: /注文の登録.*f4.*パート/ })).toMatchObject({ value: 0, max: 5 });
  summary.click();
  rerender(bar(withParts(other, { ...long, done: 10 })));
  expect(screen.getByRole("progressbar", { name: /注文の登録.*f2.*パート/ })).toBe(first);
  expect(first).toHaveProperty("value", 10);
  expect(container.querySelector("details")).toHaveAttribute("open");
  const stopped = withParts(long);
  const failedStep = stopped.steps?.map((s) => s.id === "chapters" ? { ...s, status: "failed" as const } : s);
  for (const data of [withParts(short), running, withParts(), { ...stopped, steps: failedStep }]) {
    rerender(bar(withParts(long)));
    rerender(bar(data));
    expect(screen.queryByText(/パート完了/)).not.toBeInTheDocument();
  }
});

test("通信が途切れたら古いパートを隠し、再接続・失敗・次の実行では最新の応答だけを使う", async () => {
  vi.useFakeTimers();
  try {
    vi.spyOn(api, "insights")
      .mockResolvedValueOnce(withParts(long))
      .mockRejectedValueOnce(new Error("切断"))
      .mockRejectedValueOnce(new Error("切断"))
      .mockResolvedValueOnce(withParts({ ...long, done: 12 }))
      .mockResolvedValueOnce({ ...withParts(long), status: "failed" })
      .mockResolvedValue({ ...running, status: "done" });
    vi.spyOn(api, "startInsights").mockResolvedValue(withParts({ ...long, done: 0 }));
    await act(async () => render(<Harness />));
    const poll = () => act(() => vi.advanceTimersByTimeAsync(3000));
    expect(screen.getByText("7 / 18 パート完了")).toBeVisible();
    await poll();
    expect(screen.queryByText(/注文の登録/)).toBeNull();
    await poll();
    await poll();
    expect(screen.getByText("12 / 18 パート完了")).toBeVisible();
    await poll();
    expect(screen.queryByText(/パート完了/)).toBeNull();
    await act(async () => screen.getByRole("button", { name: "作り直す" }).click());
    expect(screen.getByText("0 / 18 パート完了")).toBeVisible();
    await poll();
    expect(screen.queryByText(/パート完了/)).toBeNull();
  } finally {
    vi.useRealTimers();
  }
});

const secret = "CLI出力 sk-secret ソース本文 プロンプト";
const failure: Insights = {
  ...running, status: "failed", error: secret, failed_step: "chapters",
  steps: running.steps?.map((s) => ["modules", "chapters"].includes(s.id)
    ? { ...s, status: "failed", note: secret } : s),
};

test.each([
  ["claude", "authentication", "Claude", "認証"],
  ["codex", "authentication", "Codex", "ChatGPT"],
  ["codex", "model_unavailable", "Codex", "モデル"],
] as const)("%s の %s は失敗手順と設定への案内を出す", async (provider, error_code, name, hint) => {
  vi.spyOn(api, "insights").mockResolvedValue({ ...failure, provider, error_code, retryable: false });
  const start = vi.spyOn(api, "startInsights").mockClear();
  const settings = vi.fn();
  const { container } = render(<Harness onSettings={settings} />);
  const status = await screen.findByRole("status");
  expect(container.querySelector("summary")).toHaveTextContent("ステップ6 / 7");
  expect(container.querySelector("summary")).toHaveTextContent("止まった手順：章ごとの説明");
  expect(status).toHaveTextContent(name);
  expect(status).toHaveTextContent(hint);
  expect(status.innerHTML).not.toContain(secret);
  expect(screen.queryByRole("button", { name: /再試行|作り直す/ })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "設定を開く" }));
  expect(settings).toHaveBeenCalledOnce();
  expect(start).not.toHaveBeenCalled();
});

test.each([
  ["claude", "network", "通信"],
  ["codex", "idle_timeout", "110 秒"],
  ["claude", "rate_limit", "利用上限"],
] as const)("%s の %s はクリックしたときだけ同じ送信先で再試行する", async (provider, error_code, hint) => {
  vi.spyOn(api, "insights").mockResolvedValue({ ...failure, provider, error_code, retryable: true });
  const start = vi.spyOn(api, "startInsights").mockClear().mockResolvedValue(running);
  render(<Harness />);
  const status = await screen.findByRole("status");
  expect(status).toHaveTextContent(hint);
  expect(status.innerHTML).not.toContain(secret);
  expect(start).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "再試行" }));
  expect(start).toHaveBeenCalledExactlyOnceWith("m", provider);
  expect(await screen.findByText(/解説を作っています/)).toBeVisible();
});

test.each([
  ["input_too_large", true, "入力"],
  ["rate_limit", false, "利用上限"],
  ["network", false, "通信"],
  ["unknown", false, "理由が分かりません"],
] as const)("%s でそのまま再送できないときは再試行を出さない", async (error_code, retryable, hint) => {
  vi.spyOn(api, "insights").mockResolvedValue({ ...failure, error_code, retryable });
  render(<Harness />);
  const status = await screen.findByRole("status");
  expect(status).toHaveTextContent(hint);
  expect(status.innerHTML).not.toContain(secret);
  expect(screen.queryByRole("button", { name: /再試行|作り直す/ })).toBeNull();
});

test.each([undefined, "unknown", "未対応の原因"] as const)("旧版・不明な原因 %s は自由文を出さず従来の操作を保つ", async (error_code) => {
  vi.spyOn(api, "insights").mockResolvedValue({ ...base, consent: false, status: "failed", error: secret, error_code });
  render(<Harness />);
  const status = await screen.findByRole("status");
  expect(status).toHaveTextContent("解説を作れませんでした");
  expect(status).toHaveTextContent("理由が分かりません");
  expect(status.innerHTML).not.toContain(secret);
  expect(screen.getByRole("button", { name: "作り直す" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "設定を開く" })).toBeEnabled();
});

test("一時制限でサーバーが案内した自動再開時刻を保つ", async () => {
  const error = "AI の利用上限に達しました。15:00 に自動で続きを作ります（アプリを開いている間。「続きを作る」でも始められます）";
  vi.spyOn(api, "insights").mockResolvedValue({ ...failure, error_code: "rate_limit", retryable: true, error });
  render(<Harness />);
  const status = await screen.findByRole("status");
  expect(status).toHaveTextContent("15:00");
  expect(status).toHaveTextContent("自動");
  expect(status.innerHTML).not.toContain(secret);
});

test("手順が特定できないときは複数の失敗から推定しない", async () => {
  vi.spyOn(api, "insights").mockResolvedValue({ ...failure, failed_step: null, error_code: "unknown", retryable: false });
  render(<Harness />);
  expect(await screen.findByText("手順を見る")).toBeVisible();
  expect(screen.queryByText(/止まった手順/)).toBeNull();
});

test("再試行前に認証が失われたら例外文を伏せて設定に案内する", async () => {
  vi.spyOn(api, "insights").mockResolvedValue({ ...failure, error_code: "network", retryable: true });
  const start = vi.spyOn(api, "startInsights").mockClear().mockRejectedValue(new ApiError(409, "no_credential", secret));
  render(<Harness />);
  await userEvent.click(await screen.findByRole("button", { name: "再試行" }));
  expect(await screen.findByRole("button", { name: "設定を開く" })).toBeEnabled();
  expect(screen.queryByRole("button", { name: "再試行" })).toBeNull();
  expect(screen.getByRole("status").innerHTML).not.toContain(secret);
  expect(start).toHaveBeenCalledOnce();
});

test("再試行の受付が失敗して状態が途中に戻っても例外本文を表示しない", async () => {
  vi.spyOn(api, "insights")
    .mockResolvedValueOnce({ ...failure, error_code: "network", retryable: true })
    .mockResolvedValue({ ...running, status: "partial" });
  vi.spyOn(api, "startInsights").mockRejectedValueOnce(new Error(secret));
  render(<Harness />);
  await userEvent.click(await screen.findByRole("button", { name: "再試行" }));
  expect(await screen.findByRole("button", { name: "続きを作る" })).toBeEnabled();
  expect(screen.getByRole("status").innerHTML).not.toContain(secret);
});

const limits = {
  running: 2, waiting: 0, limit: 4, ai_limit: 32, memory_limit: 4,
  memory_pressure: "normal", reason: "ramping_up",
} as const;

function withConcurrency(concurrency: InsightConcurrency): Insights {
  const data = withParts(long);
  return { ...data, steps: data.steps?.map((s) => s.id === "chapters" ? { ...s, concurrency } : s) };
}

function concurrencyBar(data: Insights) {
  return <InsightsBar mapId="m" state={{ data, set: vi.fn(), reload: vi.fn() }} onSettings={vi.fn()} />;
}

test("狭い解説欄でも送信中と上限を章数・パート数と区別し、手順を開いても重複しない", () => {
  const { container } = render(<div style={{ width: 240 }}>{concurrencyBar(withConcurrency(limits))}</div>);
  const summary = container.querySelector("summary")!;
  expect(summary).toHaveTextContent("実行中 2件・上限 4件");
  expect(summary).toHaveTextContent("113 / 114 章");
  expect(summary).toHaveTextContent("7 / 18 パート完了");
  expect(summary).not.toHaveTextContent(/メモリ|混雑|制限/);
  summary.click();
  expect(screen.getAllByText(/実行中 2件/)).toHaveLength(1);
});

test("メモリで新規送信を止めても送信済みの件数を残し、回復時に理由を消す", () => {
  const { container, rerender } = render(concurrencyBar(withConcurrency({
    ...limits, limit: 0, memory_limit: 0, memory_pressure: "critical", reason: "memory",
  })));
  const summary = container.querySelector("summary")!;
  expect(summary).toHaveTextContent("実行中 2件・上限 0件");
  expect(summary).toHaveTextContent(/メモリ.*新規送信を停止/);
  rerender(concurrencyBar(withConcurrency({ ...limits, reason: "recovering", limit: 0, memory_limit: 0 })));
  expect(summary).toHaveTextContent("実行中 2件・上限 0件");
  expect(summary).not.toHaveTextContent(/メモリ|混雑/);
});

test.each([
  ["unknown", "memory", 1],
  ["unsupported", "no_waiting", null],
  ["normal", "capacity", 32],
  ["warning", "no_waiting", 32],
] as const)("並列状況 %s / %s だけから制限理由を推測しない", (memory_pressure, reason, memory_limit) => {
  const { container } = render(concurrencyBar(withConcurrency({
    ...limits, memory_pressure, reason, memory_limit, limit: memory_limit ?? 32,
  })));
  const summary = container.querySelector("summary")!;
  expect(summary).toHaveTextContent(`実行中 2件・上限 ${memory_limit ?? 32}件`);
  expect(summary).not.toHaveTextContent(/メモリ|混雑|制限/);
});

test("並列状況は取得失敗で消し、再接続時に AI 待ちと最新の件数だけを出す", async () => {
  vi.useFakeTimers();
  try {
    vi.spyOn(api, "insights")
      .mockResolvedValueOnce(withConcurrency({ ...limits, memory_pressure: "warning", reason: "memory" }))
      .mockRejectedValueOnce(new Error("切断"))
      .mockResolvedValueOnce(withConcurrency({ ...limits, running: 0, waiting: 1, ai_limit: 16, reason: "ai" }))
      .mockResolvedValueOnce(withParts(long))
      .mockResolvedValueOnce(withConcurrency(limits))
      .mockResolvedValue({ ...running, status: "done" });
    const { container } = await act(async () => render(<Harness />));
    const summary = container.querySelector("summary")!;
    const poll = () => act(() => vi.advanceTimersByTimeAsync(3000));
    expect(summary).toHaveTextContent(/メモリ.*制限/);
    await poll();
    expect(summary).not.toHaveTextContent(/上限|メモリ|パート完了/);
    await poll();
    expect(summary).toHaveTextContent("実行中 0件・上限 4件");
    expect(summary).toHaveTextContent("待機中 1件");
    expect(summary).toHaveTextContent(/AI.*混雑/);
    expect(summary).not.toHaveTextContent("メモリ");
    await poll();
    expect(summary).not.toHaveTextContent(/上限|待機中|混雑/);
    expect(summary).toHaveTextContent("7 / 18 パート完了");
    await poll();
    expect(summary).toHaveTextContent("実行中 2件");
    await poll();
    expect(container).not.toHaveTextContent(/実行中|上限/);
  } finally {
    vi.useRealTimers();
  }
});

test("並列状況は旧 API、別手順、終了後、件数の欠落時には残さない", () => {
  const data = withConcurrency(limits);
  const { container, rerender } = render(concurrencyBar(data));
  const step = data.steps![5];
  for (const next of [
    withParts(long),
    { ...data, status: "failed" as const },
    { ...data, steps: [{ ...step, id: "modules" }] },
    { ...data, steps: [{ ...step, status: "done" as const }] },
    { ...data, steps: [{ ...step, concurrency: { ...limits, limit: undefined } }] } as unknown as Insights,
  ]) {
    rerender(concurrencyBar(data));
    expect(container).toHaveTextContent("実行中 2件・上限 4件");
    rerender(concurrencyBar(next));
    expect(container).not.toHaveTextContent(/実行中 2件|上限 \d+件|undefined/);
  }
});

test("再利用と新規生成の件数を示し明示的に全件を作り直す", async () => {
  vi.spyOn(api, "insights").mockResolvedValue({ ...base, consent: true, status: "done", generation: { reused: 7, generated: 2 } });
  const start = vi.spyOn(api, "startInsights").mockResolvedValue({ ...base, consent: true, status: "running" });
  render(<Harness />);
  expect(await screen.findByText(/再利用 7 件・新規生成 2 件/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "すべて再生成" }));
  expect(start).toHaveBeenCalledWith("m", "claude", true);
});

const scripts = {
  items: [{ id: "docs", file: "scripts/build_docs_data.py", steps: 1907 }],
  excluded: ["docs"], pending: false, empty: false, chapters: 1, steps: 2724,
};

test.each([null, true])("送信可否 %s でも詳細設定を開かずに生成でき、設定保存では送信しない", async consent => {
  const data: Insights = { ...base, provider: "codex", consent, scripts };
  vi.spyOn(api, "insights").mockResolvedValue(data);
  vi.spyOn(api, "llm").mockResolvedValue({ configured: true, kind: null, last4: null });
  const put = vi.spyOn(api, "insightsConsent").mockResolvedValue(data);
  const start = vi.spyOn(api, "startInsights").mockResolvedValue(data);
  const all = { ...scripts, excluded: [], chapters: 2, steps: 4631 };
  const preview = vi.spyOn(api, "previewScripts").mockResolvedValue(all);
  const save = vi.spyOn(api, "saveScripts").mockResolvedValue({ ...data, scripts: all });
  render(<Harness />);
  const details = await screen.findByRole("button", { name: "詳細設定" });
  expect(screen.queryByText(/build_docs_data/)).not.toBeInTheDocument();
  expect(screen.getByText(/2,724 ステップ/)).toBeInTheDocument();
  const action = consent === null ? "名前とつながりだけで作る" : "作る";
  expect(screen.getByRole("button", { name: action })).toBeEnabled();
  await userEvent.click(details);
  const box = screen.getByRole("checkbox", { name: /build_docs_data/ });
  expect(box).not.toBeChecked();
  await userEvent.click(box);
  expect(await screen.findByText(/4,631 ステップ/)).toBeInTheDocument();
  expect(preview).toHaveBeenCalledWith("m", [], "codex");
  expect(save).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "設定を保存" }));
  expect(save).toHaveBeenCalledWith("m", [], "codex");
  await userEvent.click(await screen.findByRole("button", { name: "詳細設定" }));
  expect(screen.getByRole("checkbox")).toBeChecked();
  await userEvent.click(screen.getByRole("button", { name: "キャンセル" }));
  expect(put).not.toHaveBeenCalled();
  expect(start).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: action }));
  if (consent === null) expect(put).toHaveBeenCalledWith("m", false, "codex");
  else expect(start).toHaveBeenCalledWith("m", "codex");
});

test("補助入口だけのときは詳細設定から含め直せる", async () => {
  vi.spyOn(api, "insights").mockResolvedValue({ ...base, scripts: { ...scripts, empty: true, chapters: 0, steps: 0 } });
  render(<Harness />);
  expect(await screen.findByText(/生成対象がありません/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /作る/ })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "詳細設定" }));
  expect(screen.getByRole("checkbox")).not.toBeChecked();
});

test("以前の解説を表示中は未生成と案内せず、自動で生成しない", async () => {
  vi.spyOn(api, "insights").mockResolvedValue({ ...base, consent: true, previous: true });
  vi.spyOn(api, "llm").mockResolvedValue({ configured: true, kind: null, last4: null });
  const start = vi.spyOn(api, "startInsights");
  render(<Harness />);
  expect(await screen.findByText(/以前の解説/)).toBeInTheDocument();
  expect(screen.queryByText(/まだありません/)).not.toBeInTheDocument();
  expect(start).not.toHaveBeenCalled();
});
