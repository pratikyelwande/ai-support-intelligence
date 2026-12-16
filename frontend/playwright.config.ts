import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "tests",
  workers: 1,
  timeout: 75000,
  use: {
    baseURL: "http://127.0.0.1:5176",
    launchOptions: { executablePath: process.env.CHROMIUM_PATH },
    viewport: { width: 1360, height: 840 },
  },
  webServer: {
    command: "npm run dev -- --port 5176",
    url: "http://127.0.0.1:5176",
    reuseExistingServer: process.env.REUSE_VITE === "1",
  },
});
