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
  await userEvent.click(screen.getByRole("button", { name: "地図を作る" }));
  expect(create).toHaveBeenCalledWith("https://github.com/a/b");
  expect(await screen.findByText(/取り込んで地図を作っています/)).toBeInTheDocument();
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
