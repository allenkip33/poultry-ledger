import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev: `npm run dev` on :5173, API calls proxied to Flask on :5000.
// Prod: `npm run build` writes dist/, which Flask serves at /.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": "http://localhost:5000" } },
  build: { outDir: "dist", sourcemap: true },
  test: { environment: "jsdom", setupFiles: ["./src/test/setup.js"], globals: true },
});
