import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const fixtures = fileURLToPath(new URL("../../tests/fixtures", import.meta.url));
// Where the dev/preview servers forward /api. Override with VITE_API_PROXY_TARGET.
const apiTarget = process.env.VITE_API_PROXY_TARGET ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { "@fixtures": fixtures } },
  server: {
    port: 5173,
    proxy: { "/api": apiTarget },
    fs: { allow: [fileURLToPath(new URL("../..", import.meta.url))] },
  },
  preview: { port: 4173, proxy: { "/api": apiTarget } },
  build: {
    chunkSizeWarningLimit: 900,
    rollupOptions: {
      output: { manualChunks: { three: ["three"], react: ["react", "react-dom", "react-router-dom"] } },
    },
  },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});
