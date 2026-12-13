import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api } from "../api";
import { EntryPicker } from "./EntryPicker";

const entry = (node_id: string, path: string) => ({ node_id, framework: "fastapi", kind: "route", method: "GET", path, file: "a.py", line: 1 });

test("おすすめの入口を出し、名前で探して選べる", async () => {
  vi.spyOn(api, "roadmap").mockResolvedValue({
    functions: 1,
    reachable: 1,
    covered: 1,
    steps: [
      {
        id: "entries",
        order: 2,
        title: "t",
        why: "",
        how: "",
        omitted: 0,
        items: [{ order: 1, node_id: "app.api.users", label: "fastapi route GET /users  app.api.users", file: "a.py", line: 1, metrics: { reach: 5 }, target: null }],
      },
    ],
  });
  vi.spyOn(api, "entries").mockResolvedValue({ total: 2, offset: 0, limit: 500, items: [entry("app.api.users", "/users"), entry("app.api.items", "/items")] });
  const pick = vi.fn();
  render(<EntryPicker mapId="m" title="処理フローの追跡" what="流れ" onPick={pick} />);
  expect(await screen.findByRole("button", { name: /GET \/users/ })).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("入口を探す"), "items");
  await userEvent.click(await screen.findByRole("button", { name: /\/items/ }));
  expect(pick).toHaveBeenCalledWith("app.api.items");
});
