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

test("届かない関数は手がかりごとにまとめ、手がかりの文は 1 回だけ出す（Issue #163）", async () => {
  const u = (n: string) => ({ node_id: `app.mod.${n}`, hint: "no_inbound", file: "app/mod.py", line: 3 });
  vi.spyOn(api, "unreachable").mockResolvedValue({ total: 3, offset: 0, limit: 50, items: [u("a"), u("b"), u("c")] } as never);
  render(<GapsView mapId="m" tab="unreached" onTab={() => {}} onGo={() => {}} />);
  expect(await screen.findAllByText(/この関数を呼ぶところがありません/)).toHaveLength(1);
  expect(screen.getByText("mod.a")).toBeInTheDocument();
});
