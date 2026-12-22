import { defineConfig } from "@playwright/test";

/**
 * Browser acceptance (YAA-86). Two modes:
 *  - default: `next start` on :3000 and the API stubbed in the browser (no Docker needed).
 *  - E2E_STACK=1: BASE_URL points at the compose stack (web + api + db, FakeGateway); the `@stack` specs run too.
 */
const base = process.env.E2E_BASE_URL ?? "http://localhost:3000";
export default defineConfig({
  testDir: "./e2e",
  // Stack mode runs only the @stack specs (one student at a time: the stack has one KB and one database).
  ...(process.env.E2E_STACK ? { testMatch: /stack\/.*\.spec\.ts/, timeout: 180_000, fullyParallel: false, workers: 1 } : { testIgnore: /stack\//, timeout: 60_000, fullyParallel: true, workers: process.env.CI ? 2 : undefined }),
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: { baseURL: base, launchOptions: { args: ["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"] } },
  projects: [{ name: "chromium", use: { browserName: "chromium" } }],
  webServer: process.env.E2E_BASE_URL ? undefined : { command: "npm run start", url: base, reuseExistingServer: !process.env.CI, timeout: 120_000 },
});
