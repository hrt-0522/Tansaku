import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api, type Folder } from "../api";
import { StructureCheck } from "./StructureCheck";

const folder = (path: string, depth: number, fn: number): Folder => ({
  path,
  depth,
  files: 1,
  functions: fn,
  classes: 0,
  all_files: 1,
  all_functions: fn,
  layer: null,
});

test("フォルダをまとまりに分け、矢印を選んで、依存と比べる", async () => {
  const spy = vi.spyOn(api, "reflexion").mockResolvedValue({
    matches: [{ src: "受け口", dst: "処理", edges: 4, examples: [] }],
    divergences: [{ src: "処理", dst: "受け口", edges: 1, examples: [{ src: "a.f", dst: "b.g", file: "app/services/a.py", line: 7 }] }],
    absences: [],
    unassigned_modules: 2,
  });
  const onSource = vi.fn();
  let state = { groups: ["受け口", "処理", ""], assign: {}, arrows: [] as string[] };
  const { rerender } = render(
    <StructureCheck mapId="m" folders={[folder("app/api/", 1, 5), folder("app/services/", 1, 9)]} value={state} onChange={(v) => (state = v)} onSource={onSource} />,
  );
  const again = () =>
    rerender(<StructureCheck mapId="m" folders={[folder("app/api/", 1, 5), folder("app/services/", 1, 9)]} value={state} onChange={(v) => (state = v)} onSource={onSource} />);
  await userEvent.selectOptions(screen.getByLabelText("app/api/ のまとまり"), "受け口");
  again();
  await userEvent.selectOptions(screen.getByLabelText("app/services/ のまとまり"), "処理");
  again();
  await userEvent.click(screen.getByLabelText("受け口 → 処理"));
  again();
  await userEvent.click(screen.getByRole("button", { name: "実際の依存と比べる" }));
  expect(spy).toHaveBeenCalledWith("m", {
    groups: [
      { name: "受け口", places: ["app/api/"] },
      { name: "処理", places: ["app/services/"] },
    ],
    arrows: [{ src: "受け口", dst: "処理" }],
  });
  expect(await screen.findByText(/合う/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /a.py:7/ }));
  expect(onSource).toHaveBeenCalledWith("app/services/a.py", 7);
  expect(screen.getByText(/まとまりに入れていないモジュール 2/)).toBeInTheDocument();
});
