import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Splitter, usePaneWidth } from "./Splitter";

function Harness() {
  const [w, setW] = usePaneWidth("test", 240, 180, 400);
  return (
    <>
      <span data-testid="w">{w}</span>
      <Splitter label="左の幅" value={w} min={180} max={400} onChange={setW} />
    </>
  );
}

test("仕切りは矢印キーで幅を変え、覚えておく", async () => {
  localStorage.clear();
  render(<Harness />);
  const sep = screen.getByRole("separator", { name: "左の幅" });
  sep.focus();
  await userEvent.keyboard("{ArrowRight}");
  expect(screen.getByTestId("w")).toHaveTextContent("256");
  expect(localStorage.getItem("tansaku:pane:test")).toBe("256");
  await userEvent.keyboard("{End}");
  expect(screen.getByTestId("w")).toHaveTextContent("400");
});

function HarnessH() {
  const [h, setH] = usePaneWidth("test-h", 300, 160, 600);
  return (
    <>
      <span data-testid="h">{h}</span>
      <Splitter label="コードの高さ" value={h} min={160} max={600} onChange={setH} orientation="horizontal" />
    </>
  );
}

test("横向きの仕切りは、上下の矢印キーで高さを変える（Issue #216）", async () => {
  localStorage.clear();
  render(<HarnessH />);
  const sep = screen.getByRole("separator", { name: "コードの高さ" });
  expect(sep).toHaveAttribute("aria-orientation", "horizontal");
  sep.focus();
  await userEvent.keyboard("{ArrowDown}");
  expect(screen.getByTestId("h")).toHaveTextContent("316");
  await userEvent.keyboard("{ArrowUp}{ArrowUp}");
  expect(screen.getByTestId("h")).toHaveTextContent("284");
  expect(localStorage.getItem("tansaku:pane:test-h")).toBe("284");
});

test("仕切りには、つかめると分かる取っ手と説明を付ける（Issue #216）", () => {
  render(<Harness />);
  const sep = screen.getByRole("separator", { name: "左の幅" });
  expect(sep).toHaveAttribute("title", "ドラッグで幅を変えられます");
  expect(sep.querySelector(".splitter-grip")).not.toBeNull();
});
