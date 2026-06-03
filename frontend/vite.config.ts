import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Proxy /api to the Flask backend so the SSE stream and REST calls share an origin in dev.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://localhost:5000",
        changeOrigin: true,
      },
    },
  },
});
