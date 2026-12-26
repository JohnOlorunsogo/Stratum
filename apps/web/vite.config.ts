import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// One origin for the browser, as a hosted environment has, so the session cookie stays first-party
const services = {
  "/v1/realtime": { target: "ws://127.0.0.1:58001", ws: true },
  "/v1": { target: "http://127.0.0.1:58000" },
};
const ORIGIN = { headers: { origin: "http://localhost:55173" } };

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
    proxy: services,
  },
  // The built app, for timing it. The services know only the address above
  preview: {
    host: "localhost",
    port: 55174,
    strictPort: true,
    proxy: {
      "/v1/realtime": { ...services["/v1/realtime"], ...ORIGIN },
      "/v1": { ...services["/v1"], ...ORIGIN },
    },
  },
});
