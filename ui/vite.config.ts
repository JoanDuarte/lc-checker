import { execFileSync } from "node:child_process"
import path from "node:path"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

// The rule count comes from the Python registry, so the page never drifts from lc_checker/rules.py.
const RULE_COUNT = execFileSync("python3", ["-c", "from lc_checker.rules import RULES; print(len(RULES))"], { cwd: path.resolve(__dirname, "..") }).toString().trim()

// Built into the Python package so `python -m lc_checker.web` serves it without Node.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  define: { __RULE_COUNT__: RULE_COUNT },
  resolve: { alias: { "@": path.resolve(__dirname, "./src") } },
  build: { outDir: "../lc_checker/static", emptyOutDir: true },
  server: { proxy: { "/api": "http://127.0.0.1:8700" } },
})
