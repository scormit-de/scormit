// E2E gegen einen laufenden Wegwerf-Stapel (dev/e2e.sh setzt SCORMIT_E2E_URL).
// Browser: installiertes Chrome (Edge hängt unter Windows beim Schließen), kein Playwright-Browser-Download.
import { defineConfig } from '@playwright/test';

const baseURL = process.env.SCORMIT_E2E_URL ?? 'http://localhost:8000';
// 'chromium' = mitgelieferter Playwright-Browser (CI); sonst installiertes Chrome bzw. Edge.
const requested = process.env.SCORMIT_E2E_CHANNEL ?? 'chrome';
const channel = requested === 'chromium' ? undefined : requested;

export default defineConfig({
  testDir: 'e2e',
  timeout: 60_000,
  expect: { timeout: 10_000 },
  workers: 1,
  retries: 0,
  reporter: [['list']],
  globalSetup: './e2e/global-setup.ts',
  use: {
    baseURL,
    channel,
    locale: 'de-DE',
    actionTimeout: 15_000,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'handy-375',
      use: {
        viewport: { width: 375, height: 812 },
        deviceScaleFactor: 2,
        isMobile: true,
        hasTouch: true,
        storageState: 'e2e/.auth/admin.json',
      },
    },
  ],
});
