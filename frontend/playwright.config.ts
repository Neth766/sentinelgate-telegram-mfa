import { defineConfig, devices } from "@playwright/test";

const python = process.platform === "win32" ? "../backend/.venv/Scripts/python.exe" : "../backend/.venv/bin/python";

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:5174",
    trace: "retain-on-failure",
    colorScheme: "dark",
    // Uses the locally installed Microsoft Edge / Chrome when available (no browser download needed).
    channel: process.env.PW_CHANNEL !== undefined ? process.env.PW_CHANNEL || undefined : process.platform === "win32" ? "msedge" : undefined,
  },
  projects: [{ name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
  webServer: [
    { command: `"${python}" ../backend/scripts/e2e_server.py`, url: "http://127.0.0.1:8001/api/health", timeout: 120_000, reuseExistingServer: false },
    { command: "npx vite --port 5174 --strictPort --host 127.0.0.1", url: "http://127.0.0.1:5174", env: { SG_API_TARGET: "http://127.0.0.1:8001" }, timeout: 120_000, reuseExistingServer: false },
  ],
});
