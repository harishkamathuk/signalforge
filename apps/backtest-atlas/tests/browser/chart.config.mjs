import { defineConfig } from '@playwright/test';
import base from './connected.config.mjs';

const webServer = base.webServer;
if (!webServer || Array.isArray(webServer)) {
  throw new Error('Expected one inherited Playwright web server');
}

// Synthetic worker bindings only. No PostgreSQL, real authority or backend.
export default defineConfig({
  ...base, testMatch: ['chart.spec.mjs'], outputDir: 'chart-test-results',
  webServer: {
    ...webServer,
    command: webServer.command + ' --var SF335_CONNECTED_MODE:authentic' +
      ' --var SF335_CONNECTED_STUDY_ALIAS:example-study --var SF335_CONNECTED_API_ORIGIN:http://127.0.0.1:1' +
      ' --var SF335_CONNECTED_API_TOKEN:' + 'a'.repeat(64) +
      ' --var SF335_LOCAL_TIMING_EXCEPTION:owner-private-v1',
    url: 'http://127.0.0.1:4173/?mode=connected-authentic',
  },
});
