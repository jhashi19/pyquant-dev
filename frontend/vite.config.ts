import { defineConfig } from "vite";
import tailwind from "@tailwindcss/vite";
import { execFileSync } from "node:child_process";
const git = (...args: string[]) =>
  execFileSync("git", args, { encoding: "utf8" }).trim();
export default defineConfig({
  plugins: [tailwind()],
  define: {
    __UI_VERSION__: JSON.stringify({
      git_sha: git("rev-parse", "HEAD"),
      dirty: !!git("status", "--porcelain", "--untracked-files=all"),
    }),
  },
  server: {
    host: "127.0.0.1",
    strictPort: true,
    proxy: { "/api": process.env.PYQUANT_API_URL || "http://127.0.0.1:8000" },
  },
});
