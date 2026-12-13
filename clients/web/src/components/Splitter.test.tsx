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
