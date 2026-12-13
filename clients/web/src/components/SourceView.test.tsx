import { render, screen } from "@testing-library/react";
import { vi } from "vitest";
import { api } from "../api";
import { SourceView } from "./SourceView";

test("行番号つきでソースを出し、見る範囲を光らせる", async () => {
  const spy = vi.spyOn(api, "source").mockResolvedValue({ file: "app/a.py", start: 1, end: 3, total: 3, lines: ["import x", "def f():", "    return 1"] });
  render(<SourceView mapId="m" file="app/a.py" focus={[2, 3]} />);
  expect((await screen.findAllByRole("row"))[1]).toHaveTextContent("def f():");
  expect(spy).toHaveBeenCalledWith("m", "app/a.py");
  const rows = screen.getAllByRole("row");
  expect(rows[1]).toHaveClass("hl");
  expect(rows[0]).not.toHaveClass("hl");
  expect(screen.getByText("app/a.py")).toBeInTheDocument();
});
