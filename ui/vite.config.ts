import path from "node:path"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

// Built into the Python package so `python -m lc_checker.web` serves it without Node.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(__dirname, "./src") } },
  build: { outDir: "../lc_checker/static", emptyOutDir: true },
  server: { proxy: { "/api": "http://127.0.0.1:8700" } },
})
