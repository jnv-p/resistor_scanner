import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Dev proxy — avoids CORS entirely during local development.
    // All /api/* requests are forwarded to the FastAPI backend.
    proxy: {
      "/api": {
        target:       "http://localhost:8000",
        changeOrigin: true,
        secure:       false,
      },
    },
  },
});
