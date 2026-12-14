import "@testing-library/jest-dom/vitest";
import { beforeEach, vi } from "vitest";
import { api } from "./api";

// 学んだ記録の API は、どのテストでも既定で空の記録を返す（テストごとに上書きできる）。
beforeEach(() => {
  vi.spyOn(api, "progress").mockResolvedValue({ items: {}, updated_at: {} });
  vi.spyOn(api, "putProgress").mockResolvedValue({ items: {}, updated_at: {} });
  vi.spyOn(api, "insights").mockResolvedValue({
    consent: false,
    status: "idle",
    progress: { done: 0, total: 0 },
    error: null,
    overview: null,
    modules: {},
    features: {},
    dropped: 0,
    omitted: 0,
    source_sent: false,
  });
  vi.spyOn(api, "inside").mockRejectedValue(new Error("中身は既定では読まない"));
  vi.spyOn(api, "llm").mockResolvedValue({ configured: true, kind: "api_key", last4: "abcd" });
});
