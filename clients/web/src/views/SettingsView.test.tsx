import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api, ApiError } from "../api";
import { SettingsView } from "./SettingsView";

const VALUE = "sk-ant-" + "api03-" + "k".repeat(40) + "ABCD";

test("入れる前は、まだ入っていないと出す", async () => {
  vi.spyOn(api, "llm").mockResolvedValue({ configured: false, kind: null, last4: null });
  render(<SettingsView />);
  expect(await screen.findByText(/まだ入っていません/)).toBeInTheDocument();
});

test("入れて保存すると、末尾 4 文字だけ出し、入れた欄は空にする", async () => {
  vi.spyOn(api, "llm").mockResolvedValue({ configured: false, kind: null, last4: null });
  const save = vi.spyOn(api, "saveLlm").mockResolvedValue({ configured: true, kind: "api_key", last4: "ABCD" });
  render(<SettingsView />);
  await screen.findByText(/まだ入っていません/);
  await userEvent.click(screen.getByRole("radio", { name: /API キー/ }));
  const box = screen.getByLabelText("値");
  expect(box).toHaveAttribute("type", "password");
  expect(box).toHaveAttribute("autocomplete", "off");
  await userEvent.type(box, VALUE);
  await userEvent.click(screen.getByRole("button", { name: "保存" }));
  expect(save).toHaveBeenCalledWith("api_key", VALUE);
  expect(await screen.findByText(/…ABCD/)).toBeInTheDocument();
  expect(box).toHaveValue("");
  expect(document.body.innerHTML).not.toContain(VALUE);
});

test("サーバーが断ったら、その文を出す", async () => {
  vi.spyOn(api, "llm").mockResolvedValue({ configured: false, kind: null, last4: null });
  vi.spyOn(api, "saveLlm").mockRejectedValue(new Error("API キーのようです。種類を選び直してください"));
  render(<SettingsView />);
  await screen.findByText(/まだ入っていません/);
  await userEvent.type(screen.getByLabelText("値"), VALUE);
  await userEvent.click(screen.getByRole("button", { name: "保存" }));
  expect(await screen.findByText(/種類を選び直してください/)).toBeInTheDocument();
  expect(screen.getByLabelText("値")).toHaveValue("");
});

test("消す", async () => {
  vi.spyOn(api, "llm").mockResolvedValue({ configured: true, kind: "setup_token", last4: "WXYZ" });
  const del = vi.spyOn(api, "deleteLlm").mockResolvedValue({ configured: false, kind: null, last4: null });
  render(<SettingsView />);
  expect(await screen.findByText(/セットアップトークン …WXYZ/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "消す" }));
  expect(del).toHaveBeenCalled();
  expect(await screen.findByText(/まだ入っていません/)).toBeInTheDocument();
});

test("認証を確かめられないときは、今の認証の箱にそう書く（Issue #163）", async () => {
  vi.spyOn(api, "llm").mockRejectedValue(new ApiError(500, "keyring_unavailable", "OS のキーチェーンが使えません"));
  render(<SettingsView />);
  expect(await screen.findByText(/今の認証を確かめられませんでした/)).toBeInTheDocument();
});

test("Codex では ChatGPT ログインを案内し、Claude の値を扱わない", async () => {
  vi.spyOn(api, "llm").mockResolvedValue({ configured: false, kind: null, last4: null, provider: "codex", setup: "未認証", can_login: true });
  render(<SettingsView />);
  expect(await screen.findByLabelText("送信先")).toHaveValue("codex");
  expect(screen.getByRole("heading", { name: /gpt-6.2-sol/ })).toBeInTheDocument();
  const login = vi.spyOn(api, "loginCodex").mockResolvedValue({ provider: "codex", configured: false, kind: null, last4: null, can_login: true });
  await userEvent.click(screen.getByRole("button", { name: "ChatGPT でログイン" }));
  expect(login).toHaveBeenCalledOnce();
  expect(await screen.findByText(/ログインが完了しませんでした/)).toBeInTheDocument();
  expect(screen.queryByLabelText("値")).toBeNull();
});

test("解説中に切り替えを断られたら、Claude のまま理由を出す", async () => {
  vi.spyOn(api, "llm").mockResolvedValue({ configured: true, kind: "setup_token", last4: "ABCD" });
  const select = vi.spyOn(api, "selectProvider").mockRejectedValue(new Error("解説の完了を待ってください"));
  render(<SettingsView />);
  await screen.findByText(/…ABCD/);
  await userEvent.selectOptions(screen.getByLabelText("送信先"), "codex");
  expect(select).toHaveBeenCalledWith("codex");
  expect(await screen.findByText("解説の完了を待ってください")).toBeInTheDocument();
  expect(screen.getByLabelText("送信先")).toHaveValue("claude");
});

test("認証後も Codex の固定モデルと自動切替しないことを示す", async () => {
  vi.spyOn(api, "llm").mockResolvedValue({ provider: "codex", model: "gpt-6.2-sol", configured: true, last4: null, kind: null });
  render(<SettingsView />);
  expect(await screen.findByText("ChatGPT にログイン済みです")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: /gpt-6.2-sol/ })).toBeInTheDocument();
  expect(screen.getByText(/他のモデルに切り替えず停止/)).toBeInTheDocument();
  expect(screen.getByRole("option", { name: "Claude Opus 5.5（既定）" })).toBeInTheDocument();
});
