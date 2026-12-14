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

test("アプリの中では、アプリの選択の窓で選び、サーバーの窓は使わない", async () => {
  vi.spyOn(api, "listMaps").mockResolvedValue({ total: 0, offset: 0, limit: null, items: [] });
  const server = vi.spyOn(api, "chooseFolder");
  const open = vi.fn().mockResolvedValue("/Users/u/src/app");
  (window as { __TAURI__?: unknown }).__TAURI__ = { dialog: { open } };
  try {
    render(<StartView onOpen={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "フォルダを選ぶ" }));
    expect(await screen.findByDisplayValue("/Users/u/src/app")).toBeInTheDocument();
    expect(open).toHaveBeenCalled();
    expect(server).not.toHaveBeenCalled();
  } finally {
    delete (window as { __TAURI__?: unknown }).__TAURI__;
  }
});

// --- 読み込んだリポジトリ（Issue #190・#221）---

const head = (id: string, name: string) => ({
  id,
  root: `/data/workspaces/${id}/ws/${name}`,
  name,
  summary: { files: 3, nodes: { function: 5 }, calls: {}, entry_points: 2, frameworks: {}, unreached_functions: 0 },
});

const chapter = (id: string, order: number) => ({ id, order, kind: "feature", title: id, part: null, entry: null, steps: 3, metrics: {} });
const course = (ids: string[]) => ({ functions: 1, reachable: 1, explained: 0, unexplained: [], parts: [], chapters: ids.map((c, i) => chapter(c, i)) }) as never;

const list = (...items: ReturnType<typeof head>[]) =>
  vi.spyOn(api, "listMaps").mockResolvedValue({ total: items.length, offset: 0, limit: null, items });

async function del(name: string) {
  await userEvent.click(await screen.findByRole("button", { name: `${name} のほかの操作` }));
  await userEvent.click(screen.getByRole("menuitem", { name: "削除" }));
}

test("削除は「⋯」から選び、確かめてから消し、一覧から外す", async () => {
  list(head("a", "demo"), head("b", "other"));
  const remove = vi.spyOn(api, "deleteMap").mockResolvedValue({ deleted: "a" });
  render(<StartView onOpen={() => {}} />);
  await del("demo");
  const ask = screen.getByRole("alertdialog", { name: /demo を削除しますか/ });
  expect(ask.textContent).toMatch(/元のリポジトリやフォルダは消えません/);
  expect(remove).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "削除する" }));
  expect(remove).toHaveBeenCalledWith("a");
  expect(await screen.findByText(/demo を削除しました/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /^demo\// })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: /^other\// })).toBeInTheDocument();
});

test("やめるを押すと消さない", async () => {
  list(head("a", "demo"));
  const remove = vi.spyOn(api, "deleteMap").mockResolvedValue({ deleted: "a" });
  render(<StartView onOpen={() => {}} />);
  await del("demo");
  await userEvent.click(screen.getByRole("button", { name: "やめる" }));
  expect(remove).not.toHaveBeenCalled();
  expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: /^demo\// })).toBeInTheDocument();
});

test("消せなかったときは、理由を出して一覧に残す", async () => {
  list(head("a", "demo"));
  vi.spyOn(api, "deleteMap").mockRejectedValue(new ApiError(409, "insights_running", "解説を作っている途中です。終わってから消してください"));
  render(<StartView onOpen={() => {}} />);
  await del("demo");
  await userEvent.click(screen.getByRole("button", { name: "削除する" }));
  expect(await screen.findByText(/解説を作っている途中です/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /^demo\// })).toBeInTheDocument();
});

test("一行には、読み込んだ元（URL か手元のフォルダ）を出す", async () => {
  list({ ...head("a", "demo"), origin: { kind: "git", source: "https://github.com/a/demo", ref: null } } as ReturnType<typeof head>);
  render(<StartView onOpen={() => {}} />);
  expect(await screen.findByText("https://github.com/a/demo")).toBeInTheDocument();
  expect(screen.queryByText(/\/data\/workspaces/)).not.toBeInTheDocument();
});

test("途中まで読んだら、読んだ章の数と「続きを読む」を出し、次の章へ行く（Issue #221）", async () => {
  list(head("a", "demo"));
  vi.spyOn(api, "course").mockResolvedValue(course(["intro", "arch", "f1"]));
  vi.spyOn(api, "progress").mockResolvedValue({ items: { "course.read": ["intro"] }, updated_at: {} });
  const open = vi.fn();
  render(<StartView onOpen={open} />);
  expect(await screen.findByText("1 / 3 章")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "続きを読む" }));
  expect(open).toHaveBeenCalledWith(expect.objectContaining({ id: "a" }), { view: "guide", chapter: "arch" });
});

test("まだ読んでいなければ「読み始める」でロードマップの目次へ（Issue #221）", async () => {
  list(head("a", "demo"));
  vi.spyOn(api, "course").mockResolvedValue(course(["intro", "arch"]));
  const open = vi.fn();
  render(<StartView onOpen={open} />);
  expect(await screen.findByText("0 / 2 章")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "読み始める" }));
  expect(open).toHaveBeenCalledWith(expect.objectContaining({ id: "a" }), { view: "guide" });
});

test("進み具合が取れないときは、数を出して「開く」にする（Issue #221）", async () => {
  list(head("a", "demo"));
  vi.spyOn(api, "course").mockRejectedValue(new Error("x"));
  const open = vi.fn();
  render(<StartView onOpen={open} />);
  expect(await screen.findByText(/ファイル 3・関数 5・入口 2/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "開く" }));
  expect(open).toHaveBeenCalledWith(expect.objectContaining({ id: "a" }), undefined);
});

test("見出しは 1 つで、件数を出す（Issue #221）", async () => {
  list(head("a", "demo"), head("b", "other"));
  render(<StartView onOpen={() => {}} />);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("リポジトリを、本のように読む");
  expect(await screen.findByText("2 件")).toBeInTheDocument();
});
