import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api } from "../api";
import { GapsView } from "./GapsView";

test("結べない呼び出しを、理由の説明と場所つきで出し、場所でコードを開く", async () => {
  vi.spyOn(api, "unresolved").mockResolvedValue({
    total: 1,
    offset: 0,
    limit: 50,
    items: [{ src: "app.svc.place", raw: "self.db.save", reason: "attribute", explain: "型が分からなかった", file: "app/svc.py", line: 15 }],
  });
  vi.spyOn(api, "unreachable").mockResolvedValue({ total: 0, offset: 0, limit: 50, items: [] });
  const go = vi.fn();
  render(<GapsView mapId="m" tab="unresolved" onTab={() => {}} onGo={go} />);
  expect(await screen.findByText("self.db.save")).toBeInTheDocument();
  expect(screen.getByText(/型が分からなかった/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /svc.py:15/ }));
  expect(go).toHaveBeenCalledWith("app/svc.py", 15);
});
