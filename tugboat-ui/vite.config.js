import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// /api goes to Tugboat's local run-data server (tugboat serve, or tugboat ui --dev), if it runs.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": "http://127.0.0.1:8765" } }
});
