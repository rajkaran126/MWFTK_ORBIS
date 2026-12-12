/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const backend = process.env.ORBIS_BACKEND ?? "http://127.0.0.1:8000";

// Same-origin: the browser only ever talks to :3000; Vite proxies API + WS to FastAPI.
export default defineConfig({
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    port: 3000,
    strictPort: true,
    proxy: {
      "/api": { target: backend, changeOrigin: true },
      "/ws": { target: backend.replace(/^http/, "ws"), ws: true },
    },
  },
  preview: { host: "0.0.0.0", port: 3000 },
  test: { environment: "jsdom", include: ["src/**/*.test.{ts,tsx}"] },
});
