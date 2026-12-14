import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api } from "../api";
import { OpenCode } from "../components/Loc";
import { ArchView } from "./ArchView";

function mocks() {
  vi.spyOn(api, "layers").mockResolvedValue({
    layers: [
      { id: "api", title: "入口（API）", role: "外から呼ばれるところ", rank: 0, modules: ["app.api.routes.items"], by: "rule" },
      { id: "service", title: "中核の処理", role: "決まりごと", rank: 2, modules: ["app.crud"], by: "rule" },
      { id: "infra", title: "基盤", role: "DB など", rank: 3, modules: ["app.core.db"], by: "rule" },
    ],
    violations: [],
  });
  vi.spyOn(api, "layerGraph").mockResolvedValue({
    layers: [
      { id: "api", title: "入口（API）", role: "", rank: 0, modules: 1 },
      { id: "service", title: "中核の処理", role: "", rank: 2, modules: 1 },
      { id: "infra", title: "基盤", role: "", rank: 3, modules: 1 },
    ],
    edges: [
      { src: "api", dst: "service", count: 4, direction: "down", examples: [] },
      {
        src: "api",
        dst: "infra",
        count: 2,
        direction: "skip",
        examples: [{ src: "app.api.routes.items.read", dst: "app.core.db.get", file: "app/api/routes/items.py", line: 12 }],
      },
    ],
  });
  vi.spyOn(api, "files").mockResolvedValue({
    items: [{ path: "app/api/routes/items.py", module: "app.api.routes.items", functions: 3, classes: 0, aside: false }],
  });
}

test("層を縦に並べ、モジュール名を省かずに出す", async () => {
  mocks();
  render(<ArchView mapId="m" />);
  const list = await screen.findByRole("list", { name: "層とモジュール" });
  expect(within(list).getByText("app.api.routes.items")).toBeInTheDocument();
  expect(within(list).getByText("app/api/routes/items.py")).toBeInTheDocument();
  expect(screen.queryByText(/ほか/)).not.toBeInTheDocument();
});

test("層の依存を矢印で描き、飛び越しは赤い矢印にする", async () => {
  mocks();
  const { container } = render(<ArchView mapId="m" />);
  await screen.findByRole("img", { name: /層の依存/ });
  expect(container.querySelectorAll(".ld-edge .ld-line").length).toBe(2);
  expect(container.querySelectorAll(".ld-edge.bad .ld-line").length).toBe(1);
});

test("矢印を押すと、その依存の例を出し、場所でコードを開く", async () => {
  mocks();
  const open = vi.fn();
  render(
    <OpenCode.Provider value={open}>
      <ArchView mapId="m" />
    </OpenCode.Provider>,
  );
  await userEvent.click(await screen.findByRole("button", { name: /入口（API） → 基盤/ }));
  expect(screen.getByText(/層を飛び越して/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /items.py:12/ }));
  expect(open).toHaveBeenCalledWith("app/api/routes/items.py", 12);
});

test("図と一覧の間の幅を変えられる", async () => {
  mocks();
  render(<ArchView mapId="m" />);
  expect(await screen.findByRole("separator", { name: "依存の図の幅" })).toBeInTheDocument();
});
