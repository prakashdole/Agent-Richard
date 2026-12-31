import { defineConfig } from "vite";

// `npm run dev` serves the app on 5180 and sends /api to the Richard server, which the
// README starts on 8787. Set RICHARD_API to use a server somewhere else.
const target = process.env.RICHARD_API ?? "http://127.0.0.1:8787";

export default defineConfig({
  server: { host: "127.0.0.1", port: 5180, strictPort: true, proxy: { "/api": { target } } },
  build: { outDir: "dist", emptyOutDir: true, target: "es2022" },
});
