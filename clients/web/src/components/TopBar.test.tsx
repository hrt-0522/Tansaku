import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { TopBar } from "./TopBar";

test("上の帯には、地図が無くてもいつも設定のボタンがある", async () => {
  const onSettings = vi.fn();
  render(<TopBar onHome={() => {}} onSettings={onSettings} />);
  await userEvent.click(screen.getByRole("button", { name: /設定/ }));
  expect(onSettings).toHaveBeenCalled();
});

test("リポジトリは名前を出し、場所は全部を title に持つ", () => {
  const head = {
    id: "m",
    name: "app",
    root: "/Users/someone/very/long/path/to/app",
    summary: { files: 1, nodes: {}, calls: {}, entry_points: 0, frameworks: {}, unreached_functions: 0 },
  };
  render(<TopBar head={head} onHome={() => {}} onSettings={() => {}} />);
  expect(screen.getByText("app")).toBeInTheDocument();
  expect(screen.getByTitle("/Users/someone/very/long/path/to/app")).toBeInTheDocument();
});

test("届かない関数と結べない呼び出しの数は、押すと一覧を開く", async () => {
  const head = {
    id: "m",
    name: "app",
    root: "/r",
    summary: { files: 1, nodes: {}, calls: { unresolved: 3 }, entry_points: 0, frameworks: {}, unreached_functions: 2 },
  };
  const onGaps = vi.fn();
  render(<TopBar head={head} onHome={() => {}} onSettings={() => {}} onGaps={onGaps} />);
  await userEvent.click(screen.getByRole("button", { name: /届かない関数 2/ }));
  await userEvent.click(screen.getByRole("button", { name: /結べない呼び出し 3/ }));
  expect(onGaps.mock.calls).toEqual([["unreached"], ["unresolved"]]);
});
