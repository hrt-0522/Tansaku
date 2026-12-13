import { act, renderHook, waitFor } from "@testing-library/react";
import { vi } from "vitest";
import { api } from "./api";
import { useProgress } from "./useProgress";

beforeEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
});

test("サーバーにある記録を読む", async () => {
  vi.spyOn(api, "progress").mockResolvedValue({ items: { guide: { step: 3 } }, updated_at: {} });
  const put = vi.spyOn(api, "putProgress").mockResolvedValue({ items: {}, updated_at: {} });
  const { result } = renderHook(() => useProgress("m", "guide", "tansaku:guide:m", { step: 1 }));
  await waitFor(() => expect(result.current[0]).toEqual({ step: 3 }));
  expect(put).not.toHaveBeenCalled();
});

test("前のブラウザの記録は、サーバーに無ければ移して、ブラウザから消す", async () => {
  localStorage.setItem("tansaku:read:m", JSON.stringify(["a"]));
  vi.spyOn(api, "progress").mockResolvedValue({ items: {}, updated_at: {} });
  const put = vi.spyOn(api, "putProgress").mockResolvedValue({ items: {}, updated_at: {} });
  const { result } = renderHook(() => useProgress<string[]>("m", "roadmap.read", "tansaku:read:m", []));
  expect(result.current[0]).toEqual(["a"]);
  await waitFor(() => expect(put).toHaveBeenCalledWith("m", "roadmap.read", ["a"]));
  await waitFor(() => expect(localStorage.getItem("tansaku:read:m")).toBeNull());
});

test("変えたら、少し待ってまとめてサーバーに残す", async () => {
  vi.spyOn(api, "progress").mockResolvedValue({ items: {}, updated_at: {} });
  const put = vi.spyOn(api, "putProgress").mockResolvedValue({ items: {}, updated_at: {} });
  const { result } = renderHook(() => useProgress("m", "guide", "tansaku:guide:m", { step: 1 }));
  await waitFor(() => expect(api.progress).toHaveBeenCalled());
  act(() => result.current[1]((p) => ({ ...p, step: 2 })));
  act(() => result.current[1]((p) => ({ ...p, step: 3 })));
  expect(result.current[0]).toEqual({ step: 3 });
  await waitFor(() => expect(put).toHaveBeenCalledWith("m", "guide", { step: 3 }));
  expect(put).toHaveBeenCalledTimes(1);
});

test("サーバーに残せないときは、エラーを返す", async () => {
  vi.spyOn(api, "progress").mockResolvedValue({ items: {}, updated_at: {} });
  vi.spyOn(api, "putProgress").mockRejectedValue(new Error("down"));
  const { result } = renderHook(() => useProgress("m", "guide", "tansaku:guide:m", { step: 1 }));
  await waitFor(() => expect(api.progress).toHaveBeenCalled());
  act(() => result.current[1]({ step: 2 }));
  await waitFor(() => expect(result.current[2]).toMatch(/残せません/));
});
