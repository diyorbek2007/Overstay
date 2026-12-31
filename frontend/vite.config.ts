import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  // Loopback only. The proxy keeps the browser's Host header, which the API checks.
  server: { host: "127.0.0.1", port: 5173, proxy: { "/api": "http://127.0.0.1:8000" } },
  build: { outDir: "dist", sourcemap: false },
  test: {
    environment: "jsdom",
    setupFiles: "./src/test/setup.ts",
    css: { include: [/styles\.css/] },
    // A test that runs out of time keeps typing into the next one, so leave room for a busy computer.
    testTimeout: 20_000,
  },
});
