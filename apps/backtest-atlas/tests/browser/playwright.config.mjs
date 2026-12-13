import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: '.',
  testMatch: ['atlas.spec.mjs', 'decision-viewport.spec.mjs'],
  workers: 1,
  retries: 0,
  timeout: 45000,
  expect: { timeout: 10000 },
  reporter: [['list'], ['html', { open: 'never', outputFolder: 'playwright-report' }]],
  use: {
    baseURL: 'http://127.0.0.1:4173',
    browserName: 'chromium',
    viewport: { width: 1440, height: 1000 },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  webServer: {
    command: `"${process.env.ATLAS_WRANGLER}" dev --config .output/server/wrangler.json --local --no-bundle --ip 127.0.0.1 --port 4173`,
    cwd: process.env.ATLAS_ROOT,
    url: 'http://127.0.0.1:4173',
    timeout: 90000,
    reuseExistingServer: false,
  },
});
