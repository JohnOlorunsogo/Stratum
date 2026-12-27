import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The console's own server, never the public API
export default defineConfig({
  plugins: [react()],
  server: {
    host: "localhost",
    port: 55175,
    strictPort: true,
    proxy: { "/api": { target: "http://127.0.0.1:58002" } },
  },
});
