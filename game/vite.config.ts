import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  build: { assetsInlineLimit: 0 }, // the CSP allows files only from our own address
  server: { proxy: { "/api": "http://localhost:8787" } }, // `npx vite` for quick UI work beside `wrangler dev`
});
