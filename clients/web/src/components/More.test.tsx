import { render, screen } from "@testing-library/react";
import { More } from "./More";

test("残りがあれば「ほか N 件」を出す", () => {
  render(<More total={93} shown={50} onMore={() => {}} />);
  expect(screen.getByRole("button", { name: "ほか 43 件を見る" })).toBeInTheDocument();
});

test("全部出していれば何も出さない", () => {
  const { container } = render(<More total={3} shown={3} onMore={() => {}} />);
  expect(container).toBeEmptyDOMElement();
});
