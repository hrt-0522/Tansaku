import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { api } from "../api";
import { ReadingChangesView } from "./ReadingChangesView";

const version = { commit: null, fingerprint: "abc" };
const data = { current: version, previous: { ...version, fingerprint: "xyz" }, provider: "codex" as const, consent: true, items: [
  { file: "a.py", kind: "modified" as const, readable: true },
  { file: "gone.py", kind: "deleted" as const, readable: false },
] };
afterEach(() => vi.restoreAllMocks());

test("変更一覧を先に出し、希望時だけ解説して根拠へ移る", async () => {
  vi.spyOn(api,"readingChanges").mockResolvedValue(data);
  const explain = vi.spyOn(api,"explainChange").mockResolvedValue({ behavior:"3 を返す", impact:"合計に影響", line:2, function:"price", quote:"return 3", source_sent:true });
  const go = vi.fn();
  render(<ReadingChangesView mapId="m" onGo={go}/>);
  expect(await screen.findByText("gone.py")).toBeVisible();
  expect(explain).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button",{name:/Codex で解説/}));
  expect(await screen.findByText(/合計に影響/)).toBeVisible();
  await userEvent.click(screen.getByRole("button",{name:/price/}));
  expect(go).toHaveBeenCalledWith("a.py",2);
});

test("失敗しても一覧を残し、内部エラーを出さない", async () => {
  vi.spyOn(api,"readingChanges").mockResolvedValue(data);
  vi.spyOn(api,"explainChange").mockRejectedValue(new Error("SECRET"));
  render(<ReadingChangesView mapId="m" onGo={vi.fn()}/>);
  await userEvent.click(await screen.findByRole("button",{name:/Codex で解説/}));
  expect(await screen.findByText(/解説できません/)).toBeVisible();
  expect(screen.getByText("gone.py")).toBeVisible();
  expect(document.body.textContent).not.toContain("SECRET");
});

test.each([
  [null, /初回/],
  [version, /差分はありません/],
] as const)("比較できない場合と差分なしを区別する %j", async (previous, message) => {
  vi.spyOn(api, "readingChanges").mockResolvedValue({ ...data, previous, items: [] });
  render(<ReadingChangesView mapId="m" onGo={vi.fn()} />);
  expect(await screen.findByText(message)).toBeVisible();
  expect(screen.queryByRole("button")).toBeNull();
});

test.each([null, false])("本文の許可がない間は送信操作を出さない %j", async (consent) => {
  vi.spyOn(api, "readingChanges").mockResolvedValue({ ...data, consent });
  const grant = vi.spyOn(api, "insightsConsent");
  render(<ReadingChangesView mapId="m" onGo={vi.fn()} />);
  expect(await screen.findByText("a.py")).toBeVisible();
  expect(screen.queryByRole("button", { name: /Codex で解説/ })).toBeNull();
  expect(grant).not.toHaveBeenCalled();
});

test("差分の確認だけでは送らず、宛先と前後の抜粋を確認してから送る", async () => {
  vi.spyOn(api, "readingChanges").mockResolvedValue(data);
  const before = { line: 3501, quote: "return 1" };
  const after = { line: 3501, quote: "return 2" };
  vi.spyOn(api, "previewChange").mockResolvedValue({
    verified: true, token: "digest", before: [{ ...before, changed: true }],
    after: [{ ...after, changed: true }], truncated: false,
  });
  const send = vi.spyOn(api, "compareChange").mockResolvedValue({ before, after, change: "戻り値が変わります", impact: "" });
  render(<ReadingChangesView mapId="m" onGo={vi.fn()} />);
  await userEvent.click((await screen.findAllByRole("button", { name: /変更行を確認/ }))[0]);
  expect(await screen.findByText(/return 1/)).toBeVisible();
  const button = screen.getByRole("button", { name: /Codex に送って/ });
  expect(button).toBeDisabled();
  expect(send).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("checkbox"));
  await userEvent.click(button);
  expect(await screen.findByText(/戻り値が変わります/)).toBeVisible();
  expect(send).toHaveBeenCalledWith("m", expect.objectContaining({ allow_previous: true, preview: "digest", provider: "codex" }));
});

test("Git と指紋が一致しない場合は今回だけの解説を残す", async () => {
  vi.spyOn(api, "readingChanges").mockResolvedValue(data);
  vi.spyOn(api, "previewChange").mockResolvedValue({ verified: false, reason: "mismatch" });
  render(<ReadingChangesView mapId="m" onGo={vi.fn()} />);
  await userEvent.click((await screen.findAllByRole("button", { name: /変更行を確認/ }))[0]);
  expect(await screen.findByText(/指紋が一致しません/)).toBeVisible();
  expect(screen.getByRole("button", { name: /今回のみ/ })).toBeEnabled();
  expect(screen.queryByRole("checkbox")).toBeNull();
});
