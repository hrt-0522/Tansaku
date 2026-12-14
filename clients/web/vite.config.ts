/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// 作った画面はサーバー（tansaku serve）が配る（docs/adr/0033-web-client-tech.md）
export default defineConfig({
  plugins: [react()],
  build: { outDir: "../../src/tansaku/entrypoints/server/web", emptyOutDir: true },
  server: { proxy: { "/api": "http://127.0.0.1:8765" } },
  test: { environment: "jsdom", globals: true, setupFiles: ["./src/setupTests.ts"], css: { include: [/styles\.css/] } },
});
