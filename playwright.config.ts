import { defineConfig } from '@playwright/test';

const PORT = 8021;
// A fresh database for every run, so a test never depends on what an earlier run left behind.
const DATA_DIR = `.tmp/e2e-${Date.now()}`;

// Uses the Microsoft Edge already installed on the machine (no browser download).
// The backend serves the built web app from ./dist, so run `npm run build` and `npm run samples` first.
export default defineConfig({
  testDir: 'tests/e2e',
  timeout: 120_000,
  fullyParallel: false,
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    channel: 'msedge',
    trace: 'off',
  },
  webServer: {
    command: 'node tools/run-python.mjs -m queue_analytics',
    url: `http://127.0.0.1:${PORT}/health/ready`,
    env: {
      QUEUE_ANALYTICS_PORT: String(PORT),
      QUEUE_ANALYTICS_STATIC_DIR: 'dist',
      QUEUE_ANALYTICS_DATA_DIR: DATA_DIR,
    },
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
