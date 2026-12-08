import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: { "/api": { target: process.env.SG_API_TARGET ?? "http://127.0.0.1:8000", changeOrigin: false } },
  },
  preview: { port: 4173, proxy: { "/api": { target: "http://127.0.0.1:8000" } } },
  build: { sourcemap: false, chunkSizeWarningLimit: 900 },
});
