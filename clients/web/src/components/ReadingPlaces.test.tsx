import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api, type Outline } from "../api";
import { CodeView } from "../views/CodeView";

const file = "orders.py";
const def = { id: "orders.run", name: "run", kind: "function", parent: "orders", line: 1, line_end: 2 };
const lines = ["def run():", "    return 42"];
const progress = { items: { guide: { step: 2 } }, updated_at: {} };
function source(rows: string[], defs: Outline["defs"]) {
  vi.mocked(api.source).mockResolvedValue({ file, start: 1, end: rows.length, total: rows.length, lines: rows });
  vi.mocked(api.outline).mockResolvedValue({ file, module: "orders", calls: [], defs });
}

beforeAll(async () => {
  // jsdom には Web Crypto とモーダルの実装がない。
  vi.stubGlobal("crypto", (await vi.importActual<{ webcrypto: Crypto }>("node:crypto")).webcrypto);
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
});

beforeEach(() => {
  vi.spyOn(api, "files").mockResolvedValue({ items: [] });
  vi.spyOn(api, "source");
  vi.spyOn(api, "outline");
  vi.spyOn(api, "links").mockRejectedValue(new Error());
  source(lines, [def]);
  const records = new Map<string, unknown>();
  vi.mocked(api.progress).mockImplementation(async (id) => ({
    ...progress, items: { ...progress.items, ...records.get(id) as object },
  }));
  vi.mocked(api.putProgress).mockImplementation(async (id, key, value) => {
    records.set(id, { [key]: value });
    return progress;
  });
});

async function open() {
  const button = await screen.findByRole("button", { name: "しおりと履歴" });
  button.focus();
  await userEvent.keyboard("{Enter}");
  return screen.findByRole("dialog");
}

test("関数と行を別に保存し、別プロジェクトでは出さず、行がずれても同じ箇所を開く", async () => {
  const go = vi.fn();
  const view = render(<CodeView mapId="a" file={file} line={2} onGo={go} />);
  await open();
  await userEvent.click(await screen.findByRole("button", { name: "この関数にしおりを追加" }));
  await userEvent.click(screen.getByRole("button", { name: "この行にしおりを追加" }));
  await waitFor(() => expect(api.putProgress).toHaveBeenLastCalledWith("a", "reading.places", expect.objectContaining({
    bookmarks: [expect.anything(), expect.anything()],
  })));
  expect(JSON.stringify(vi.mocked(api.putProgress).mock.calls)).not.toContain("return 42");
  view.rerender(<CodeView mapId="b" onGo={go} />);
  expect(await within(await open()).findByText("しおりはありません。")).toBeVisible();
  source(["# comment", ...lines], [{ ...def, line: 2, line_end: 3 }]);
  view.rerender(<CodeView mapId="a" onGo={go} />);
  await open();
  await userEvent.click(await screen.findByRole("button", { name: /再開/ }));
  await waitFor(() => expect(go).toHaveBeenCalledWith(file, 3));
});

test("削除や同じ位置の別の関数へは移らず、履歴の消去としおりの解除は独立する", async () => {
  const go = vi.fn();
  const view = render(<CodeView mapId="a" file={file} line={2} onGo={go} />);
  await open();
  await userEvent.click(await screen.findByRole("button", { name: "この行にしおりを追加" }));
  source(["def other():", lines[1]], []);
  await userEvent.click(screen.getByRole("button", { name: /再開/ }));
  expect(await screen.findByText(/場所を確認できません/)).toBeVisible();
  expect(go).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "履歴をすべて削除" }));
  expect(screen.getByText("履歴はありません。")).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: /しおりを解除：/ }));
  expect(screen.getByText("しおりはありません。")).toBeVisible();
  view.unmount();
});

test("記録が読めないときに空の履歴で上書きしない", async () => {
  vi.mocked(api.progress).mockRejectedValue(new Error());
  render(<CodeView mapId="a" file={file} line={2} onGo={vi.fn()} />);
  await open();
  expect(await within(screen.getByRole("dialog")).findByText(/記録を読み込めません/)).toBeVisible();
  expect(api.putProgress).not.toHaveBeenCalled();
});

test("最近の20件だけを新しい順に残し、同じ箇所を先頭へ移す", async () => {
  const { visit } = await import("../readingPlaces");
  const places = Array.from({ length: 21 }, (_, offset) => ({ file, scope: def.id, offset, digest: "abc" }));
  const history = places.reduce<typeof places>((list, p) => visit(list, p), []);
  expect(history).toEqual(places.slice(1).reverse());
  expect(visit(history, places[3])).toEqual([places[3], ...history.filter(p => p !== places[3])]);
});

test("本文が変わった関数、重複した定義、削除済みファイルでは移動しない", async () => {
  const go = vi.fn();
  render(<CodeView mapId="a" file={file} line={2} onGo={go} />);
  await open();
  const resume = await screen.findByRole("button", { name: /再開/ });
  source([lines[0], "    return 0"], [def]);
  await userEvent.click(resume);
  expect(await screen.findByText(/場所を確認できません/)).toBeVisible();
  source(lines, [def, def]);
  await userEvent.click(resume);
  vi.mocked(api.source).mockRejectedValue(new Error());
  await userEvent.click(resume);
  expect(go).not.toHaveBeenCalled();
});

test("上下キーで選んだ行を履歴に残し、個別に削除してもほかの進捗を変更しない", async () => {
  render(<CodeView mapId="a" file={file} line={1} onGo={vi.fn()} />);
  await waitFor(() => expect(api.putProgress).toHaveBeenCalled());
  screen.getByLabelText(/上下キー/).focus();
  await userEvent.keyboard("{ArrowDown}");
  await open();
  const remove = await screen.findByRole("button", { name: /履歴から削除：.*2 行目/ });
  await userEvent.click(remove);
  await waitFor(() => expect(api.putProgress).toHaveBeenLastCalledWith("a", "reading.places", {
    bookmarks: [], history: [expect.objectContaining({ offset: 0 })],
  }));
  expect(vi.mocked(api.putProgress).mock.calls.every(([, key]) => key === "reading.places")).toBe(true);
});

test("同じファイルを開いたまま再開しても、古いソースに新しい行番号を当てない", async () => {
  const go = vi.fn();
  const view = render(<CodeView mapId="a" file={file} line={2} onGo={go} />);
  await open();
  const resume = await screen.findByRole("button", { name: /再開/ });
  source(["# moved", ...lines], [{ ...def, line: 2, line_end: 3 }]);
  await userEvent.click(resume);
  await waitFor(() => expect(go).toHaveBeenCalledWith(file, 3));
  view.rerender(<CodeView mapId="a" file={file} line={3} onGo={go} />);
  await waitFor(() => expect(view.container.querySelector("tr.hl")).toHaveTextContent("return 42"));
});

test("定義の行では関数のしおりと明示し、同じ関数の中から解除できる", async () => {
  const go = vi.fn();
  const view = render(<CodeView mapId="a" file={file} line={1} onGo={go} />);
  await open();
  await userEvent.click(await screen.findByRole("button", { name: "この関数にしおりを追加" }));
  view.rerender(<CodeView mapId="a" file={file} line={2} onGo={go} />);
  await screen.findByRole("button", { name: "この行にしおりを追加" });
  await userEvent.click(screen.getByRole("button", { name: "この関数のしおりを解除" }));
  expect(screen.getByText("しおりはありません。")).toBeVisible();
});

test("関数の外の行ではファイルが変わったら同じ行番号に戻らない", async () => {
  const go = vi.fn();
  source(["import sys", ...lines], [{ ...def, line: 2, line_end: 3 }]);
  render(<CodeView mapId="a" file={file} line={1} onGo={go} />);
  await open();
  await userEvent.click(await screen.findByRole("button", { name: "この行にしおりを追加" }));
  source(lines, [def]);
  await userEvent.click(screen.getByRole("button", { name: "orders.py · 1 行目" }));
  expect(await screen.findByText(/場所を確認できません/)).toBeVisible();
  expect(go).not.toHaveBeenCalled();
});

test("保存できなかった場合は知らせ、続く操作で未保存分も送る", async () => {
  vi.mocked(api.putProgress).mockRejectedValueOnce(new Error());
  render(<CodeView mapId="a" file={file} line={2} onGo={vi.fn()} />);
  const dialog = await open();
  expect(await within(dialog).findByText("記録を保存できません。")).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "この行にしおりを追加" }));
  await waitFor(() => expect(within(dialog).queryByRole("alert")).toBeNull());
  expect(api.putProgress).toHaveBeenLastCalledWith("a", "reading.places", {
    bookmarks: [expect.objectContaining({ offset: 1 })], history: [expect.objectContaining({ offset: 1 })],
  });
});

test("変更の根拠が3000行目より後でも定義を照合して再開する", async () => {
  const go = vi.fn();
  vi.mocked(api.outline).mockResolvedValue({ file, module: "orders", calls: [], defs: [{ ...def, line: 3500, line_end: 3501 }] });
  vi.mocked(api.source).mockImplementation(async (_, file, start = 1) => ({
    file, start, end: start === 1 ? 3000 : 3501, total: 3501,
    lines: start === 1 ? [] : [...Array(3500 - start).fill(""), ...lines],
  }));
  render(<CodeView mapId="a" file={file} line={3501} onGo={go} />);
  await open();
  await userEvent.click(await screen.findByRole("button", { name: "この行にしおりを追加" }));
  await userEvent.click(screen.getByRole("button", { name: /再開/ }));
  await waitFor(() => expect(go).toHaveBeenCalledWith(file, 3501));
});
