/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vitest/config";
import path from "node:path";

// Dev: API na :8000 (server/), SPA na :5173 com proxy /api.
// Prod: `vite build` gera web/dist, servida pelo próprio uvicorn.
// Test: vitest usa o mesmo alias e roda em ambiente node (testes de estado/regras).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
    host: "127.0.0.1",
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks: {
          "vendor-map": ["maplibre-gl"],
          "vendor-react": ["react", "react-dom", "@tanstack/react-query", "zustand"],
        },
      },
    },
  },
  test: {
    environment: "node",
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
