import { defineConfig } from "@playwright/test";

/**
 * PRISM-LAB end-to-end tests run against a REAL running backend (which serves the built frontend).
 * Required: PRISM_E2E_CREDS = path to the JSON written by `python -m app.cli provision-demo-users --output <file>`.
 * Optional: PRISM_E2E_BASE (default http://localhost:8000), PRISM_E2E_SHOTS (directory for documentation screenshots).
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  workers: 1,
  fullyParallel: false,
  retries: 0,
  reporter: [["list"], ["junit", { outputFile: "../reports/e2e-junit.xml" }], ["json", { outputFile: "../reports/e2e-results.json" }]],
  use: { baseURL: process.env.PRISM_E2E_BASE ?? "http://localhost:8000", viewport: { width: 1600, height: 1000 }, deviceScaleFactor: process.env.PRISM_E2E_SHOTS ? 2 : 1, trace: "off", screenshot: "only-on-failure" },
});
