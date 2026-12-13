import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { TopBar } from "./TopBar";

test("上の帯には、地図が無くてもいつも設定のボタンがある", async () => {
  const onSettings = vi.fn();
  render(<TopBar onHome={() => {}} onSettings={onSettings} />);
  await userEvent.click(screen.getByRole("button", { name: /設定/ }));
  expect(onSettings).toHaveBeenCalled();
});
