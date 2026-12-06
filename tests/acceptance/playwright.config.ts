import { defineConfig, devices } from "@playwright/test";
import { join } from "node:path";

const evidence = process.env.AGN_EVIDENCE_DIR;
const baseURL = process.env.AGN_WEB_URL;
const sources = [baseURL, process.env.AGN_API_URL, process.env.AGN_RPC_URL];
if (!evidence || !baseURL || sources.some(source => {
  if (!source) return true;
  const url = new URL(source);
  return url.protocol !== "http:" || url.hostname !== "127.0.0.1";
})) {
  throw new Error("Start the isolated acceptance environment with npm run verify.");
}

export default defineConfig({
  testDir: ".",
  testMatch: "workflow.spec.ts",
  forbidOnly: true,
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 90_000,
  globalTimeout: 360_000,
  expect: { timeout: 8_000 },
  outputDir: join(evidence, "browser-artifacts"),
  reporter: [["list"], ["junit", { outputFile: join(evidence, "playwright.xml") }]],
  use: {
    ...devices["Desktop Chrome"],
    baseURL,
    actionTimeout: 8_000,
    navigationTimeout: 15_000,
    screenshot: "only-on-failure",
  },
});
