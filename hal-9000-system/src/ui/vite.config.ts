import { defineConfig } from "vite";

export default defineConfig({
  build: {
    target: "esnext",
    outDir: "dist",
    emptyOutDir: true,
  },
  server: {
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:9000",
      "/fonts": "http://127.0.0.1:9000",
      "/ws": {
        target: "ws://127.0.0.1:9000",
        ws: true,
      },
    },
  },
});
