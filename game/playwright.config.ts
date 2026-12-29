import { defineConfig, devices } from "@playwright/test";

// On your own machine this uses the Chrome you already have; CI installs Playwright's Chromium.
const channel = process.env.CI ? undefined : "chrome";

export default defineConfig({
  testDir: "e2e",
  fullyParallel: true,
  workers: 2,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: "list",
  use: { baseURL: "http://localhost:8799", trace: "retain-on-failure", channel },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], channel } },
    { name: "phone", use: { ...devices["Pixel 7"], channel } },
  ],
  webServer: {
    command:
      "npm run build && npx wrangler d1 migrations apply DB --local --persist-to .wrangler/e2e && npx wrangler dev --port 8799 --persist-to .wrangler/e2e",
    url: "http://localhost:8799",
    timeout: 120_000,
  },
});
