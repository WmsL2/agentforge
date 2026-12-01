import { defineConfig, devices } from "@playwright/test";
import { basename, isAbsolute } from "node:path";

const collectionOnly = process.argv.includes("--list");
const demoDir = process.env.ATOMIC7_DEMO_DIR;
if (!collectionOnly && (
  process.env.AGENTFORGE_ATOMIC7_CONNECTED !== "1" ||
  !demoDir || !isAbsolute(demoDir) || !basename(demoDir).startsWith("agentforge-atomic7-") ||
  process.env.BACKEND_URL !== "http://127.0.0.1:18702" ||
  process.env.NEXT_PUBLIC_SITE_URL !== "http://localhost:18701"
)) {
  throw new Error("Connected Playwright requires the isolated Atomic 7 harness");
}

export default defineConfig({
  testDir: "./e2e-connected",
  testMatch: "demo.connected.ts",
  outputDir: demoDir ? `${demoDir}/browser-output` : undefined,
  timeout: 95_000,
  globalTimeout: 310_000,
  expect: { timeout: 10_000 },
  workers: 1,
  retries: 0,
  fullyParallel: false,
  forbidOnly: true,
  reporter: collectionOnly
    ? [["json", { outputFile: demoDir ? `${demoDir}/collection.json` : undefined }]]
    : [
        ["junit", { outputFile: `${demoDir}/connected.xml` }],
        ["json", { outputFile: `${demoDir}/runner.json` }],
      ],
  use: {
    ...devices["Desktop Chrome"],
    baseURL: "http://localhost:18701",
    trace: "off",
    screenshot: "off",
    video: "off",
    actionTimeout: 12_000,
    navigationTimeout: 20_000,
  },
});
