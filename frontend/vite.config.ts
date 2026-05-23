import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "path";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: {
    port: 5173,
    proxy: {
      "/auth": "http://127.0.0.1:8000",
      "/query": "http://127.0.0.1:8000",
      "/csv": "http://127.0.0.1:8000",
      "/health": "http://127.0.0.1:8000",
      "/db": "http://127.0.0.1:8000",
    },
  },
});
