import { readFileSync } from "node:fs";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Ports from tugboat.toml's [ui] table, so they are set in one place.
const toml = readFileSync(new URL("../tugboat.toml", import.meta.url), "utf8");
const ui = (toml.split(/^\[ui\]\s*$/m)[1] || "").split(/^\[/m)[0];
const setting = key => {
  const line = ui.split(/\r?\n/).find(l => l.split("=")[0].trim() === key);
  return line ? Number(line.split("=")[1].split("#")[0].trim()) : undefined;
};

// /api goes to Tugboat's local run-data server (tugboat serve, or tugboat ui --dev), if it runs.
export default defineConfig({
  plugins: [react()],
  server: { port: setting("dev_port"), proxy: { "/api": `http://127.0.0.1:${setting("port")}` } }
});
