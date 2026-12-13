import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api } from "../api";
import { StartView } from "./StartView";

test("GitHub の URL も入れられ、source として送る", async () => {
  vi.spyOn(api, "listMaps").mockResolvedValue({ total: 0, offset: 0, limit: null, items: [] });
  const create = vi.spyOn(api, "createMap").mockReturnValue(new Promise(() => {}));
  render(<StartView onOpen={() => {}} />);
  await userEvent.type(screen.getByLabelText(/GitHub の URL か手元のフォルダ/), "https://github.com/a/b");
  await userEvent.click(screen.getByRole("button", { name: "地図を作る" }));
  expect(create).toHaveBeenCalledWith("https://github.com/a/b");
  expect(await screen.findByText(/取り込んで地図を作っています/)).toBeInTheDocument();
});
