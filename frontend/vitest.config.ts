import path from "node:path";
import { defineConfig } from "vitest/config";

export default defineConfig({
  resolve: { alias: { "@": path.join(__dirname, "src") } },
  // tsconfig keeps "jsx": "preserve" for Next; component tests (*.test.tsx) need the JSX compiled here.
  oxc: { jsx: { runtime: "automatic" } },
  test: { include: ["src/**/*.test.ts", "src/**/*.test.tsx"], environment: "node" },
});
