import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

const backendTarget = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      "/auth": backendTarget,
      "/users": backendTarget,
      "/conversations": backendTarget,
      "/ws": {
        target: backendTarget,
        ws: true,
        changeOrigin: true,
      },
      "/health": backendTarget,
      "/docs": backendTarget,
      "/openapi.json": backendTarget,
    },
  },
});
