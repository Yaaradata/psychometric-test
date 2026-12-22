import { defineConfig } from "@playwright/test";

// The stack is started by CI (or `make e2e-up`), not by Playwright: db + migrate + api + web.
export default defineConfig({
  testDir: "tests",
  fullyParallel: false, // one student at a time; the stack has one KB and one database
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  timeout: 120_000,
  expect: { timeout: 15_000 },
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { browserName: "chromium" } }],
});
