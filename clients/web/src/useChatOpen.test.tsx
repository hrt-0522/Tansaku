// チャットを開いて始めるか（Issue #161）。Claude とつながっておらず、まだ選んでいなければ畳んで始める。
import { renderHook, waitFor, act } from "@testing-library/react";
import { vi } from "vitest";
import { api } from "./api";
import { useChatOpen } from "./useChatOpen";

beforeEach(() => localStorage.clear());

test("つながっておらず、まだ選んでいなければ、畳んで始める", async () => {
  vi.spyOn(api, "llm").mockResolvedValue({ configured: false, kind: null, last4: null } as never);
  const { result } = renderHook(() => useChatOpen());
  await waitFor(() => expect(result.current[0]).toBe(false));
});

test("つながっていれば、開いて始める", async () => {
  const { result } = renderHook(() => useChatOpen());
  await waitFor(() => expect(result.current[0]).toBe(true));
});

test("一度選んだら、その選び方を守る", async () => {
  vi.spyOn(api, "llm").mockResolvedValue({ configured: false, kind: null, last4: null } as never);
  localStorage.setItem("tansaku:chat", "open");
  const { result } = renderHook(() => useChatOpen());
  await new Promise((r) => setTimeout(r, 10));
  expect(result.current[0]).toBe(true);
  act(() => result.current[1](false));
  expect(localStorage.getItem("tansaku:chat")).toBe("closed");
});
