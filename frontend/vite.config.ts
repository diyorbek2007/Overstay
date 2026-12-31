import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The headers of the service (overstay/api/headers.py): no other website may show this page in a
// frame and borrow a click, not even while you develop. Only the rule default-src is left out,
// because Vite adds scripts and styles of its own to the page. src/devServer.test.ts compares both.
const headers = {
  "Content-Security-Policy":
    "img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
  "X-Frame-Options": "DENY",
  "Cross-Origin-Resource-Policy": "same-origin",
};

export default defineConfig({
  plugins: [react()],
  // Loopback only. The proxy keeps the browser's Host header, which the API checks and compares with
  // the origin of a write. Written as a plain address, the target would replace it.
  server: {
    host: "127.0.0.1",
    port: 5173,
    headers,
    proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: false } },
  },
  build: { outDir: "dist", sourcemap: false },
  test: {
    environment: "jsdom",
    setupFiles: "./src/test/setup.ts",
    css: { include: [/styles\.css/] },
    // A test that runs out of time keeps typing into the next one, so leave room for a busy computer.
    testTimeout: 20_000,
  },
});
