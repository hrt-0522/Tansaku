import { render, screen, within } from "@testing-library/react";
import { vi } from "vitest";
import { api, type Feature } from "../api";
import { FeaturesView } from "./FeaturesView";

const f = (id: string, reach: number, aside: boolean): Feature => ({
  id,
  name: id.split(".").slice(-1)[0],
  module: id,
  framework: "fastapi",
  entries: [`${id}.run`],
  reach,
  named_by: "program",
  aside,
});

test("本体の機能を届く関数の多い順に出し、テスト・見本は畳んでおく", async () => {
  vi.spyOn(api, "features").mockResolvedValue({
    total: 3,
    offset: 0,
    limit: null,
    items: [f("app.users", 3, false), f("app.items", 9, false), f("tests.fixtures.x", 50, true)],
  });
  render(<FeaturesView mapId="m" onFlow={() => {}} />);
  const table = await screen.findByRole("table", { name: "本体の機能" });
  const rows = within(table).getAllByRole("row").slice(1);
  expect(rows[0]).toHaveTextContent("items");
  expect(rows[1]).toHaveTextContent("users");
  expect(within(table).queryByText("x")).not.toBeInTheDocument();
  expect(screen.getByText("テスト・見本・スパイク 1", { selector: "summary" })).toBeInTheDocument();
});

test("同じモジュールの行は 1 つにまとめ、種類は使う人の言葉で出す（Issue #163）", async () => {
  const a = { ...f("app.cli.main", 5, false), id: "a", framework: "project_scripts", entries: ["app.cli.main"] };
  const b = { ...f("app.cli.main", 5, false), id: "b", framework: "script", entries: ["app.cli.main"] };
  const w = { ...f("app.api", 9, false), id: "w", framework: "fastapi" };
  vi.spyOn(api, "features").mockResolvedValue({ total: 3, offset: 0, limit: null, items: [a, b, w] });
  render(<FeaturesView mapId="m" onFlow={() => {}} />);
  const table = await screen.findByRole("table", { name: "本体の機能" });
  expect(within(table).getAllByRole("row").slice(1)).toHaveLength(2);
  expect(within(table).getByText("Web API")).toBeInTheDocument();
  expect(within(table).getByText(/コマンド/)).toBeInTheDocument();
  expect(within(table).queryByText(/project_scripts|fastapi/)).not.toBeInTheDocument();
});
