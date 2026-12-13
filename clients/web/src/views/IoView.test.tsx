import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api, type IoView as Io } from "../api";
import { IoView } from "./IoView";

const node = (id: string, file = "a.py") => ({ id, kind: "function", name: id, file, line: 1, line_end: 2 });

const io: Io = {
  entry: node("app.api.users.register"),
  receives: [
    { kind: "body", id: "app.models.UserIn", raw: "UserIn", depth: 1, status: "resolved", line: 3, node: node("app.models.UserIn", "app/models.py") },
    { kind: "depends", id: "app.api.deps.get_db", raw: "Depends(get_db)", depth: 1, status: "resolved", line: 3, node: node("app.api.deps.get_db") },
    { kind: "depends", id: null, raw: "Depends()", depth: 1, status: "unresolved", line: 3, node: null },
  ],
  modules: [
    { module: "app.api.users", layer: "api", functions: 1, file: "app/api/users.py" },
    { module: "app.crud", layer: "service", functions: 2, file: "app/crud.py" },
  ],
  externals: [
    { package: "sqlmodel", calls: 16, names: ["sqlmodel.Session.add", "sqlmodel.Session.commit", "sqlmodel.select", "sqlmodel.Field", "sqlmodel.Session"] },
    { package: "builtins", calls: 1, names: ["builtins.len"] },
  ],
  unresolved: 1,
};

test("受け取るもの・頼るモジュール・外のライブラリを出す", async () => {
  const spy = vi.spyOn(api, "io").mockResolvedValue(io);
  render(<IoView mapId="m" entry="app.api.users.register" onPick={() => {}} onFlow={() => {}} />);
  expect(await screen.findByText("UserIn")).toBeInTheDocument();
  expect(screen.getByText("本文の形")).toBeInTheDocument();
  expect(screen.getByText("Depends()")).toBeInTheDocument();
  expect(screen.getByText("結べない")).toBeInTheDocument();
  expect(screen.getByText("app.crud")).toBeInTheDocument();
  expect(screen.getByText("処理")).toBeInTheDocument();
  expect(screen.getByText("sqlmodel")).toBeInTheDocument();
  expect(screen.getByText(/結べないつながり 1/)).toBeInTheDocument();
  expect(spy).toHaveBeenCalledWith("m", "app.api.users.register");
});

test("外のライブラリの名前は 4 つまで出し、残りは開ける", async () => {
  vi.spyOn(api, "io").mockResolvedValue(io);
  render(<IoView mapId="m" entry="app.api.users.register" onPick={() => {}} onFlow={() => {}} />);
  await screen.findByText("sqlmodel");
  expect(screen.queryByText("Session")).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /あと 1/ }));
  expect(screen.getByText("Session")).toBeInTheDocument();
});

test("入口が無ければ、何を見る画面かと、入口の選び方を出す", async () => {
  vi.spyOn(api, "roadmap").mockResolvedValue({ functions: 0, reachable: 0, covered: 0, steps: [] });
  vi.spyOn(api, "entries").mockResolvedValue({ total: 0, offset: 0, limit: 500, items: [] });
  render(<IoView mapId="m" onPick={() => {}} onFlow={() => {}} />);
  expect(screen.getByText(/受け取るもの/)).toBeInTheDocument();
  expect(await screen.findByText(/おすすめできる入口がありません/)).toBeInTheDocument();
  expect(screen.getByLabelText("入口を探す")).toBeInTheDocument();
});
