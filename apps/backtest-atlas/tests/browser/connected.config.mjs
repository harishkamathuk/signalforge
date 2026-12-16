import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: '.',
  testMatch: ['connected.spec.mjs'],
  workers: 1,
  retries: 0,
  timeout: 120000,
  expect: { timeout: 15000 },
  reporter: [['list']],
  outputDir: 'connected-test-results',
  use: {
    baseURL: 'http://127.0.0.1:4173',
    browserName: 'chromium',
    actionTimeout: 15000,
    viewport: { width: 1440, height: 1000 },
    // Fictional only, but avoid retaining network traces containing continuation tokens.
    trace: 'off',
    screenshot: 'off',
  },
  webServer: {
    command: '"' + process.env.ATLAS_WRANGLER + '" dev --config .output/server/wrangler.json --local --no-bundle --ip 127.0.0.1 --port 4173',
    cwd: process.env.ATLAS_ROOT,
    url: 'http://127.0.0.1:4173',
    timeout: 90000,
    reuseExistingServer: false,
  },
});
