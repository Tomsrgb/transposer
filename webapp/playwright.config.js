import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./tests/browser",
  timeout: 120_000,
  expect: { timeout: 25_000 },
  workers: 2,
  use: { baseURL: "http://127.0.0.1:4173/score-transposer/", trace: "retain-on-failure" },
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"] } },
    { name: "firefox", use: { ...devices["Desktop Firefox"] } },
    { name: "webkit", use: { ...devices["Desktop Safari"] } },
    { name: "mobile-webkit", use: { ...devices["iPhone 13"] } },
    ...(process.env.EDGE_BIN ? [
      { name: "edge", use: { ...devices["Desktop Edge"], launchOptions: { executablePath: process.env.EDGE_BIN } } },
    ] : []),
  ],
  webServer: {
    command: "node tests/static-server.mjs",
    url: "http://127.0.0.1:4173/score-transposer/",
    reuseExistingServer: false,
  },
});
