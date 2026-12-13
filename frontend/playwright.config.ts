import { defineConfig, devices } from "@playwright/test";

// Run via ../scripts/e2e.sh, which starts an isolated API (test database) and web server.
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3001",
    trace: "off",
    locale: "ar-OM",
    timezoneId: "Asia/Muscat",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
});
