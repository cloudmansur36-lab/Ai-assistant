import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The admin app is served from the backend at /admin in production.
// Dev requests proxy to the local API; set VITE_PROXY_TARGET to point elsewhere.
export default defineConfig(({ mode }) => ({
  base: "/admin/",
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target:
          mode === "production" ? "https://robinx.example.com" : "http://localhost:8000",
        changeOrigin: true,
      },
    },
  },
  build: { outDir: "dist", sourcemap: false },
}));
