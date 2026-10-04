import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Kiosk runs full-screen on a dedicated mini PC; expose on the LAN so a staff
// laptop can preview it, and keep the dev port stable for the orchestrator's
// local reverse-proxy/launch scripts.
export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 4170,
  },
  preview: {
    host: true,
    port: 4173,
  },
});
