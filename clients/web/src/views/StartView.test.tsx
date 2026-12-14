import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api, ApiError } from "../api";
import { StartView } from "./StartView";

test("GitHub の URL も入れられ、source として送る", async () => {
  vi.spyOn(api, "listMaps").mockResolvedValue({ total: 0, offset: 0, limit: null, items: [] });
  const create = vi.spyOn(api, "createMap").mockReturnValue(new Promise(() => {}));
  render(<StartView onOpen={() => {}} />);
  await userEvent.type(screen.getByLabelText(/リポジトリの URL またはローカルのフォルダ/), "https://github.com/a/b");
  await userEvent.click(screen.getByRole("button", { name: "読み込む" }));
  expect(create).toHaveBeenCalledWith("https://github.com/a/b");
  expect(await screen.findByText(/読み込んでいます/)).toBeInTheDocument();
});

test("フォルダを選ぶで手元のフォルダを開いてたどり、選んだ場所を入れる", async () => {
  vi.spyOn(api, "listMaps").mockResolvedValue({ total: 0, offset: 0, limit: null, items: [] });
  const dirs = vi.spyOn(api, "dirs").mockImplementation(async (path?: string) =>
    path === "/home/u/src"
      ? { path: "/home/u/src", parent: "/home/u", items: [{ name: "app", path: "/home/u/src/app", repo: true }] }
      : path
        ? { path, parent: "/home/u/src", items: [] }
        : { path: "/home/u", parent: "/home", items: [{ name: "src", path: "/home/u/src", repo: false }] },
  );
  vi.spyOn(api, "chooseFolder").mockRejectedValue(new ApiError(501, "picker_unavailable", "出せません"));
  render(<StartView onOpen={() => {}} />);
  await userEvent.click(screen.getByRole("button", { name: "フォルダを選ぶ" }));
  await userEvent.click(await screen.findByRole("button", { name: /📁 src/ }));
  expect(dirs).toHaveBeenLastCalledWith("/home/u/src");
  await userEvent.click(await screen.findByRole("button", { name: /📁 app/ }));
  await screen.findByText("/home/u/src/app");
  await userEvent.click(screen.getByRole("button", { name: "このフォルダを使う" }));
  expect(screen.getByLabelText(/リポジトリの URL またはローカルのフォルダ/)).toHaveValue("/home/u/src/app");
});

test("Mac では Finder の選択の窓で選んだ場所を入れる", async () => {
  vi.spyOn(api, "listMaps").mockResolvedValue({ total: 0, offset: 0, limit: null, items: [] });
  const choose = vi.spyOn(api, "chooseFolder").mockResolvedValue({ path: "/Users/u/src/app" });
  render(<StartView onOpen={() => {}} />);
  await userEvent.click(screen.getByRole("button", { name: "フォルダを選ぶ" }));
  expect(choose).toHaveBeenCalled();
  expect(await screen.findByDisplayValue("/Users/u/src/app")).toBeInTheDocument();
  expect(screen.queryByRole("dialog", { name: "フォルダを選ぶ" })).not.toBeInTheDocument();
});

test("Finder の窓でやめたら、入力欄はそのまま", async () => {
  vi.spyOn(api, "listMaps").mockResolvedValue({ total: 0, offset: 0, limit: null, items: [] });
  vi.spyOn(api, "chooseFolder").mockResolvedValue({ path: null });
  render(<StartView onOpen={() => {}} />);
  await userEvent.type(screen.getByLabelText(/リポジトリの URL/), "~/x");
  await userEvent.click(screen.getByRole("button", { name: "フォルダを選ぶ" }));
  expect(screen.getByLabelText(/リポジトリの URL/)).toHaveValue("~/x");
});

// --- 読み込んだリポジトリを消す（Issue #190）---

const head = (id: string, name: string) => ({
  id,
  root: `/data/workspaces/${id}/ws/${name}`,
  name,
  summary: { files: 3, nodes: { function: 5 }, calls: {}, entry_points: 2, frameworks: {}, unreached_functions: 0 },
});

test("削除は確かめてから消し、一覧から外す", async () => {
  vi.spyOn(api, "listMaps").mockResolvedValue({ total: 2, offset: 0, limit: null, items: [head("a", "demo"), head("b", "other")] });
  const del = vi.spyOn(api, "deleteMap").mockResolvedValue({ deleted: "a" });
  render(<StartView onOpen={() => {}} />);
  await userEvent.click(await screen.findByRole("button", { name: "demo を削除" }));
  const ask = screen.getByRole("alertdialog", { name: /demo を削除しますか/ });
  expect(ask.textContent).toMatch(/元のリポジトリやフォルダは消えません/);
  expect(del).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "削除する" }));
  expect(del).toHaveBeenCalledWith("a");
  expect(await screen.findByText(/demo を削除しました/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /^demoファイル/ })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: /^otherファイル/ })).toBeInTheDocument();
});

test("やめるを押すと消さない", async () => {
  vi.spyOn(api, "listMaps").mockResolvedValue({ total: 1, offset: 0, limit: null, items: [head("a", "demo")] });
  const del = vi.spyOn(api, "deleteMap").mockResolvedValue({ deleted: "a" });
  render(<StartView onOpen={() => {}} />);
  await userEvent.click(await screen.findByRole("button", { name: "demo を削除" }));
  await userEvent.click(screen.getByRole("button", { name: "やめる" }));
  expect(del).not.toHaveBeenCalled();
  expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: /^demoファイル/ })).toBeInTheDocument();
});

test("消せなかったときは、理由を出して一覧に残す", async () => {
  vi.spyOn(api, "listMaps").mockResolvedValue({ total: 1, offset: 0, limit: null, items: [head("a", "demo")] });
  vi.spyOn(api, "deleteMap").mockRejectedValue(new ApiError(409, "insights_running", "解説を作っている途中です。終わってから消してください"));
  render(<StartView onOpen={() => {}} />);
  await userEvent.click(await screen.findByRole("button", { name: "demo を削除" }));
  await userEvent.click(screen.getByRole("button", { name: "削除する" }));
  expect(await screen.findByText(/解説を作っている途中です/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /^demoファイル/ })).toBeInTheDocument();
});

test("カードには、読み込んだ元（URL か手元のフォルダ）を出す（Issue #190）", async () => {
  const m = { ...head("a", "demo"), origin: { kind: "git", source: "https://github.com/a/demo", ref: null } };
  vi.spyOn(api, "listMaps").mockResolvedValue({ total: 1, offset: 0, limit: null, items: [m] });
  render(<StartView onOpen={() => {}} />);
  expect(await screen.findByText("https://github.com/a/demo")).toBeInTheDocument();
  expect(screen.queryByText(/\/data\/workspaces/)).not.toBeInTheDocument();
});
