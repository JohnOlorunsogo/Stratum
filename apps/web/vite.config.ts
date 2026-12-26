import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// One origin for the browser, as a hosted environment has, so the session cookie stays first-party
export default defineConfig({
  // Loaded on demand. Found late, it would reload the page someone is already using
  optimizeDeps: {
    include: ["@stratum/ui > @tiptap/react", "@stratum/ui > @tiptap/starter-kit"],
  },
  plugins: [react()],
  server: {
    host: "localhost",
    port: 55173,
    strictPort: true,
    proxy: {
      "/v1/realtime": { target: "ws://127.0.0.1:58001", ws: true },
      "/v1": "http://127.0.0.1:58000",
    },
  },
});
