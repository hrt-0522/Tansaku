import "@testing-library/jest-dom/vitest";
import { beforeEach, vi } from "vitest";
import { api } from "./api";

// 学んだ記録の API は、どのテストでも既定で空の記録を返す（テストごとに上書きできる）。
beforeEach(() => {
  vi.spyOn(api, "progress").mockResolvedValue({ items: {}, updated_at: {} });
  vi.spyOn(api, "putProgress").mockResolvedValue({ items: {}, updated_at: {} });
});
