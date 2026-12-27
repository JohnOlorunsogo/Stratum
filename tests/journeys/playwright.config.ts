import { defineConfig, devices } from "@playwright/test";

const start = process.env.CI
  ? "../../scripts/dev.sh"
  : "echo 'Start the app with make dev' && exit 1";

export default defineConfig({
  testDir: ".",
  fullyParallel: true,
  workers: 2,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  // The hosted machine runs everything at once on few processors. What has to be fast is timed by
  // the tests themselves, not by these
  timeout: process.env.CI ? 90_000 : 30_000,
  expect: { timeout: process.env.CI ? 15_000 : 5_000 },
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: "http://localhost:55173",
    trace: process.env.CI ? "retain-on-failure" : "off",
    // A step that cannot be done fails with its name, not with the whole journey's time
    actionTimeout: 15_000,
  },
  projects: [
    { name: "setup", testMatch: "sample.setup.ts", use: devices["Desktop Chrome"] },
    {
      name: "journeys",
      testMatch: "*.spec.ts",
      testIgnore: ["speed.spec.ts", "size.spec.ts"],
      dependencies: ["setup"],
      use: devices["Desktop Chrome"],
    },
    // Runs alone, after the rest, so it times the product and not a crowded machine
    {
      name: "speed",
      workers: 1,
      testMatch: ["speed.spec.ts", "size.spec.ts"],
      dependencies: ["journeys"],
      // Recording 1,000 cards would be most of what is timed
      use: { ...devices["Desktop Chrome"], trace: "off" },
    },
  ],
  webServer: {
    command: start,
    url: "http://localhost:55173/v1/auth/providers",
    reuseExistingServer: true,
    // To see on the hosted machine what kept a page waiting
    stdout: process.env.CI ? "pipe" : "ignore",
  },
});
