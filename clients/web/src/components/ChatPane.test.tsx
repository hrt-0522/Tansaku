import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api, ApiError } from "../api";
import { ChatPane } from "./ChatPane";

const ctx = { view: "flow", entry: "app.api.r", zoom: 1 };

beforeEach(() => {
  vi.spyOn(api, "llm").mockResolvedValue({ configured: true, kind: "api_key", last4: "ABCD" });
});

test("聞くと、今見ているものを添えて送り、答えに AI の印と場所を付ける", async () => {
  const spy = vi.spyOn(api, "chat").mockResolvedValue({
    answer: "r は crud.c を呼びます（app/crud.py:3）",
    origin: "llm",
    queries: [{ tool: "flow", args: { entry: "app.api.r" } }],
    nodes: ["app.api.r"],
    cited: [
      { file: "app/crud.py", line: 3, known: true },
      { file: "x/nope.py", line: 9, known: false },
    ],
    source_sent: false,
  });
  render(<ChatPane mapId="m" label="app.api.r › 段 1" context={ctx} onSettings={() => {}} />);
  await userEvent.type(screen.getByLabelText("質問"), "何を呼ぶ？");
  await userEvent.click(screen.getByRole("button", { name: "送る" }));
  expect(spy).toHaveBeenCalledWith("m", { provider: "claude", question: "何を呼ぶ？", context: ctx, history: [] });
  expect(await screen.findByText(/crud.c を呼びます/)).toBeInTheDocument();
  expect(screen.getByText("何を呼ぶ？")).toBeInTheDocument();
  expect(screen.queryByText("AI の言葉")).not.toBeInTheDocument();
  expect(screen.getByText("crud.py:3")).toBeInTheDocument();
  expect(screen.getByText(/見当たらない/)).toBeInTheDocument();
  expect(screen.getByText(/使った問い合わせ 1/)).toBeInTheDocument();
  expect(screen.getByLabelText("質問")).toHaveValue("");
});

test("2 回目は前のやり取りを添える", async () => {
  const spy = vi.spyOn(api, "chat").mockResolvedValue({ answer: "はい", origin: "llm", queries: [], nodes: [], cited: [], source_sent: false });
  render(<ChatPane mapId="m" label="x" context={ctx} onSettings={() => {}} />);
  await userEvent.type(screen.getByLabelText("質問"), "一つ目");
  await userEvent.click(screen.getByRole("button", { name: "送る" }));
  await screen.findByText("はい");
  await userEvent.type(screen.getByLabelText("質問"), "二つ目");
  await userEvent.click(screen.getByRole("button", { name: "送る" }));
  expect(spy).toHaveBeenLastCalledWith("m", {
    provider: "claude",
    question: "二つ目",
    context: ctx,
    history: [
      { role: "user", text: "一つ目" },
      { role: "assistant", text: "はい" },
    ],
  });
});

test("認証が無ければ、設定へ案内する", async () => {
  vi.spyOn(api, "chat").mockRejectedValue(new ApiError(409, "no_credential", "LLM の認証が入っていません"));
  const settings = vi.fn();
  render(<ChatPane mapId="m" label="x" context={ctx} onSettings={settings} />);
  await userEvent.type(screen.getByLabelText("質問"), "q");
  await userEvent.click(screen.getByRole("button", { name: "送る" }));
  await userEvent.click(await screen.findByRole("button", { name: "設定で認証を入れる" }));
  expect(settings).toHaveBeenCalled();
});

test("認証がまだ無いときは、初めから案内を出し、入力を止める", async () => {
  vi.spyOn(api, "llm").mockResolvedValue({ configured: false, kind: null, last4: null });
  const settings = vi.fn();
  render(<ChatPane mapId="m" label="x" context={ctx} onSettings={settings} />);
  expect(await screen.findByText(/まだ Claude とつながっていません/)).toBeInTheDocument();
  expect(screen.getByLabelText("質問")).toBeDisabled();
  await userEvent.click(screen.getByRole("button", { name: "設定を開く" }));
  expect(settings).toHaveBeenCalled();
});

test("設定を開く先が無いとき（設定の画面にいるとき）は、そのボタンを出さない（Issue #161）", async () => {
  vi.spyOn(api, "llm").mockResolvedValue({ configured: false, kind: null, last4: null } as never);
  render(<ChatPane mapId="m" label="設定" context={{ view: "settings", zoom: 2 }} />);
  expect(await screen.findByText(/まだ Claude とつながっていません/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "設定を開く" })).not.toBeInTheDocument();
});

test("送る許可があるリポジトリでは、コードも読んで答えると知らせる", async () => {
  vi.spyOn(api, "insights").mockResolvedValue({ source_sent: true } as Awaited<ReturnType<typeof api.insights>>);
  render(<ChatPane mapId="m" label="x" context={ctx} onSettings={() => {}} />);
  expect(await screen.findByText(/コードの中身も読んで答えます/)).toBeInTheDocument();
});

test("送る許可が無ければ、コードの中身は読まないと知らせる", async () => {
  vi.spyOn(api, "insights").mockResolvedValue({ source_sent: false } as Awaited<ReturnType<typeof api.insights>>);
  render(<ChatPane mapId="m" label="x" context={ctx} onSettings={() => {}} />);
  expect(await screen.findByText(/コードの中身は読みません/)).toBeInTheDocument();
});

test("Codex のチャットは送信先を明示する", async () => {
  vi.spyOn(api, "llm").mockResolvedValue({ provider: "codex", configured: true, kind: null, last4: null });
  const chat = vi.spyOn(api, "chat").mockRejectedValue(new Error("未接続"));
  render(<ChatPane mapId="m" label="x" context={ctx} />);
  await screen.findByText("Codex と話す");
  await userEvent.type(screen.getByLabelText("質問"), "質問");
  await userEvent.click(screen.getByRole("button", { name: "送る" }));
  expect(chat).toHaveBeenCalledWith("m", { question: "質問", provider: "codex", context: ctx, history: [] });
});
