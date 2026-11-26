import { defineConfig } from '@playwright/test';

/**
 * One browser test covers the acceptance criterion that matters most:
 * a status change reaches a *second* tab without a manual refresh.
 *
 * The API is the SQLite + fakeredis demo stack, so no Docker/PG/Redis needed.
 * Both servers are started by Playwright and reused if already running.
 */
export default defineConfig({
  testDir: './e2e',
  timeout: 90_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: 'http://localhost:3000',
    // Use the installed Chrome; no `playwright install` download required.
    channel: 'chrome',
    trace: 'retain-on-failure',
  },
  webServer: [
    {
      command: '.venv\\Scripts\\python.exe scripts/dev_stack.py',
      cwd: '../api',
      url: 'http://127.0.0.1:8000/docs',
      reuseExistingServer: true,
      timeout: 120_000,
    },
    {
      command: 'npm run dev',
      url: 'http://localhost:3000/login',
      reuseExistingServer: true,
      timeout: 180_000,
    },
  ],
});
