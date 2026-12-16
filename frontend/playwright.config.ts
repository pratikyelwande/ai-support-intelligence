import { defineConfig } from "@playwright/test";

const tlsPort = process.env.E2E_LOCAL_TLS_PORT;
if (tlsPort && !/^[0-9]{1,5}$/.test(tlsPort))
  throw new Error("Invalid test port");
const preview = process.env.E2E_PREVIEW === "1";
export default defineConfig({
  testDir: "tests",
  workers: 1,
  timeout: 90000,
  use: {
    baseURL: tlsPort ? "https://127.0.0.1:" + tlsPort : "http://127.0.0.1:5176",
    // The disposable loopback certificate is trusted by the Python probe only.
    ignoreHTTPSErrors: Boolean(tlsPort),
    launchOptions: { executablePath: process.env.CHROMIUM_PATH },
    viewport: { width: 1360, height: 840 },
  },
  webServer: tlsPort
    ? undefined
    : {
        command: preview
          ? "npx --no-install vite preview --host 127.0.0.1 --port 5176 --strictPort"
          : "npm run dev -- --port 5176",
        url: "http://127.0.0.1:5176",
        reuseExistingServer: process.env.REUSE_VITE === "1",
      },
});
