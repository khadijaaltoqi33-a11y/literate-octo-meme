import { defineConfig } from "vitest/config";
import path from "node:path";

// Unit tests for pure client logic (money display, exact form arithmetic, link safety, demo tour order).
export default defineConfig({
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  test: { include: ["src/**/*.test.ts"], environment: "node" },
});
