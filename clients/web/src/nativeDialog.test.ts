import { afterEach, expect, test, vi } from "vitest";
import { nativeFolderPicker } from "./nativeDialog";

afterEach(() => {
  delete (window as { __TAURI__?: unknown }).__TAURI__;
});

test("ブラウザでは使えない（null）", () => {
  expect(nativeFolderPicker()).toBeNull();
});

test("アプリの中では、アプリの選択の窓でフォルダを選ぶ", async () => {
  const open = vi.fn().mockResolvedValue("/Users/u/src/app");
  (window as { __TAURI__?: unknown }).__TAURI__ = { dialog: { open } };
  const pick = nativeFolderPicker();
  expect(pick).not.toBeNull();
  await expect(pick!("/Users/u")).resolves.toBe("/Users/u/src/app");
  expect(open).toHaveBeenCalledWith({ directory: true, multiple: false, defaultPath: "/Users/u" });
});

test("やめたら null", async () => {
  (window as { __TAURI__?: unknown }).__TAURI__ = { dialog: { open: vi.fn().mockResolvedValue(null) } };
  await expect(nativeFolderPicker()!(undefined)).resolves.toBeNull();
});
