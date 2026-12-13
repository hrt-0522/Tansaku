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
  await userEvent.click(await screen.findByRole("button", { name: /地図の情報だけで作る/ }));
  expect(put).toHaveBeenCalledWith("m", false);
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
  expect(screen.getByText("AI が書いた")).toBeInTheDocument();
  expect(screen.getByText(/app.nope/)).toBeInTheDocument();
});
