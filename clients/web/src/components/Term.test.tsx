import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { GLOSSARY } from "../glossary";
import { Term, TermList } from "./Term";

test("言葉を押すと、やさしい説明が出て、もう一度押すと閉じる", async () => {
  render(
    <p>
      <Term k="entry">入口</Term>から読みます
    </p>,
  );
  const word = screen.getByRole("button", { name: /入口/ });
  expect(word).toHaveAttribute("title", GLOSSARY.entry.short);
  await userEvent.click(word);
  expect(screen.getByRole("note")).toHaveTextContent(GLOSSARY.entry.long);
  await userEvent.click(word);
  expect(screen.queryByRole("note")).not.toBeInTheDocument();
});

test("このページの言葉を、畳んだ一覧にまとめて出す", async () => {
  render(<TermList keys={["entry", "calls", "depends"]} />);
  const summary = screen.getByText(/このページの言葉/);
  expect(summary.closest("details")?.open).toBe(false);
  await userEvent.click(summary);
  expect(screen.getByText(GLOSSARY.depends.long)).toBeInTheDocument();
});

test("どの言葉にも、短い説明と、例を交えた長い説明がある", () => {
  for (const t of Object.values(GLOSSARY)) {
    expect(t.word.length).toBeGreaterThan(0);
    expect(t.short.length).toBeGreaterThan(5);
    expect(t.long.length).toBeGreaterThan(t.short.length);
  }
});
