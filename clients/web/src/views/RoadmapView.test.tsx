import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api, type Roadmap } from "../api";
import { RoadmapView } from "./RoadmapView";

const item = (order: number, node_id: string, file: string) => ({
  order,
  node_id,
  label: `${node_id}（関数 3・モジュール 1）`,
  file,
  line: 1,
  metrics: { functions: 3, modules: 1 },
  target: null,
});

function map(all: boolean): Roadmap {
  const items = [item(1, "app", "src/app/__init__.py")];
  if (all) items.push(item(2, "lib", "lib/__init__.py"));
  return {
    functions: 10,
    reachable: 8,
    covered: 6,
    steps: [{ id: "overview", order: 1, title: "全体の形をつかむ", why: "w", how: "h", items, omitted: all ? 0 : 1 }],
  };
}

test("全体の形はフォルダで出し、ほか N 件を開ける", async () => {
  localStorage.clear();
  const spy = vi.spyOn(api, "roadmap").mockImplementation(async (_id, all) => map(!!all));
  render(<RoadmapView mapId="m" onFlow={() => {}} />);
  expect(await screen.findByText("src/app/")).toBeInTheDocument();
  expect(screen.queryByText(/__init__\.py/)).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "ほか 1 件を見る" }));
  expect(await screen.findByText("lib/")).toBeInTheDocument();
  expect(spy).toHaveBeenLastCalledWith("m", true);
});

test("読んだ印はサーバーに残す", async () => {
  localStorage.clear();
  vi.spyOn(api, "roadmap").mockImplementation(async (_id, all) => map(!!all));
  render(<RoadmapView mapId="m" onFlow={() => {}} />);
  const box = await screen.findByRole("checkbox", { name: /読んだ/ });
  await userEvent.click(box);
  await waitFor(() => expect(api.putProgress).toHaveBeenCalledWith("m", "roadmap.read", expect.any(Array)));
});
