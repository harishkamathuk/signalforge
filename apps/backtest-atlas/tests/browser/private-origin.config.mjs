import { defineConfig } from '@playwright/test';
import base from './connected.config.mjs';

const webServer = base.webServer;
if (!webServer || Array.isArray(webServer)) {
  throw new Error('Expected one inherited Playwright web server');
}

// Exercise the real worker's HTTP request adaptation with a fictional gateway
// hostname, not a real tailnet or any private evidence.
export default defineConfig({
  ...base, testMatch: ['private-origin.spec.mjs'], outputDir: 'private-origin-test-results',
  webServer: {
    ...webServer,
    command: webServer.command + ' --var SF335_CONNECTED_MODE:authentic' +
      ' --var SF335_CONNECTED_STUDY_ALIAS:example-study --var SF335_CONNECTED_API_ORIGIN:http://127.0.0.1:4191' +
      ' --var SF335_CONNECTED_API_TOKEN:' + 'a'.repeat(64) +
      ' --var SF335_CONNECTED_BROWSER_ORIGIN:https://example.example-tailnet.ts.net',
    url: 'http://127.0.0.1:4173/?mode=connected-authentic',
  },
});
