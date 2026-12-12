/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const backend = process.env.VYOMA_BACKEND ?? "http://127.0.0.1:8000";

// Avoid Chrome net::ERR_CACHE_OPERATION_NOT_SUPPORTED on 206 Partial Content responses for local MP4s.
const mediaCacheFix = {
  name: "vyoma-media-cache-fix",
  configureServer(server: { middlewares: { use: (fn: (req: any, res: any, next: () => void) => void) => void } }) {
    server.middlewares.use((req, res, next) => {
      if (typeof req.url === "string" && req.url.startsWith("/assets/media/")) {
        const origSetHeader = res.setHeader.bind(res);
        res.setHeader = (name: string, value: unknown) => {
          if (name.toLowerCase() === "cache-control") return origSetHeader(name, "no-store");
          return origSetHeader(name, value);
        };
        res.setHeader("Cache-Control", "no-store");
      }
      next();
    });
  },
};

// Same-origin: the browser only ever talks to :3000; Vite proxies API + WS to FastAPI.
export default defineConfig({
  plugins: [react(), mediaCacheFix],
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
