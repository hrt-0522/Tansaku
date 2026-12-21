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
  expect(screen.getByText("この入口には表示できる記録がありません。")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "本文の形" })).toBeInTheDocument();
  expect(screen.getByText("Depends()")).toBeInTheDocument();
  expect(screen.getAllByText("結べない")[0]).toBeInTheDocument();
  expect(screen.getByText("app.crud")).toBeInTheDocument();
  expect(screen.queryByText(/届く点/)).not.toBeInTheDocument();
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

test("上から ①受け取るもの ②通るモジュール（層の順）③外のライブラリ の順に読む", async () => {
  vi.spyOn(api, "io").mockResolvedValue({
    ...io,
    modules: [
      { module: "app.crud", layer: "service", functions: 2, file: "app/crud.py" },
      { module: "app.api.users", layer: "api", functions: 1, file: "app/api/users.py" },
    ],
  });
  render(<IoView mapId="m" entry="app.api.users.register" onPick={() => {}} onFlow={() => {}} />);
  expect(await screen.findByText(/この機能に何が入ってきて、どこを通り、何に頼るか/)).toBeInTheDocument();
  const heads = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent ?? "");
  expect(heads[0]).toMatch(/① 受け取るもの/);
  expect(heads[1]).toMatch(/② 通るモジュール/);
  expect(heads[2]).toMatch(/③ 頼る外のライブラリ/);
  const layers = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent ?? "");
  expect(layers[0]).toMatch(/API（受け口）/);
  expect(layers[1]).toMatch(/処理/);
});

test("入口を変えるで、一覧に戻る", async () => {
  vi.spyOn(api, "io").mockResolvedValue(io);
  const clear = vi.fn();
  render(<IoView mapId="m" entry="app.api.users.register" onPick={() => {}} onFlow={() => {}} onClear={clear} />);
  await userEvent.click(await screen.findByRole("button", { name: "入口を変える" }));
  expect(clear).toHaveBeenCalled();
});

test("入口の戻り値注釈・response_model・明示した例外を元の行と出す", async () => {
  vi.spyOn(api, "io").mockResolvedValue({
    ...io,
    outputs: [
      { kind: "response_model", raw: "Public", line: 2 },
      { kind: "returns", raw: "User | None", line: 3 },
      { kind: "raises", raw: "errors.Missing", line: 7 },
    ],
  });
  render(<IoView mapId="m" entry="app.api.users.register" onPick={() => {}} onFlow={() => {}} />);
  await screen.findByText("UserIn");
  for (const text of ["response_model", "Public", "戻り値の型注釈", "User | None", "raise", "errors.Missing"]) {
    expect(screen.getByText(text)).toBeInTheDocument();
  }
  expect(screen.getByText(/a.py:7/)).toBeInTheDocument();
});

test("各モデルと同じ行に対応するメソッド・パスと元の行を表示する", async () => {
  vi.spyOn(api, "io").mockResolvedValue({
    ...io,
    outputs: [
      { kind: "response_model", raw: "Public", line: 6, methods: ["GET"], path: "/v1/users" },
      { kind: "response_model", raw: "None", line: 8, methods: ["POST", "PUT"], path: "/v1/new" },
      { kind: "response_model", raw: "Legacy", line: 9 },
    ],
  });
  render(<IoView mapId="m" entry={io.entry.id} onPick={() => {}} onFlow={() => {}} />);
  const get = (await screen.findByText("Public")).closest("li");
  expect(get).toHaveTextContent("GET /v1/users");
  expect(get).toHaveTextContent("a.py:6");
  const post = screen.getByText("None").closest("li");
  expect(post).toHaveTextContent("POST, PUT /v1/new");
  expect(post).toHaveTextContent("a.py:8");
  expect(screen.getByText("Legacy").closest("li")).not.toHaveTextContent(/GET|POST|undefined/);
});

test("8 層を決まった順に出し、未知と空の層は最後の「そのほか」にまとめる", async () => {
  const ids = ["custom", "test", "deps", "migration", "infra", "", "model", "service", "unclassified", "api"];
  vi.spyOn(api, "io").mockResolvedValue({
    ...io,
    modules: ids.map((layer, i) => ({ module: `app.m${i}`, layer, functions: 1, file: "m.py" })),
  });
  render(<IoView mapId="m" entry="app.api.users.register" onPick={() => {}} onFlow={() => {}} />);
  await screen.findByText("そのほか");
  const layers = screen.getAllByRole("heading", { level: 3 });
  expect(layers.map((h) => h.textContent)).toEqual([
    "API（受け口） 1", "依存の注入 1", "処理 1", "モデル 1", "基盤 1",
    "DB の移行 1", "テスト 1", "まだ分けていない 1", "そのほか 2",
  ]);
});
