import { test, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { writeFileSync } from 'node:fs';

const first = '2025-10-31T00:05:00+00:00';
const second = '2025-10-31T00:10:00+00:00';
const split = '2026-07-01T00:00:00+00:00';
const mode = '/?mode=connected-fictional';
const prefix = '/api/research/v1/studies/fixture-study/decisions';
const headers = { 'x-sf335-connected': '1' };
const detail = (page, id) => page.getByRole('article', { name: 'Connected decision ' + id });
const row = (page, id) => page.getByRole('button', { name: 'Select connected decision ' + id });
const ready = async (page) => {
  try {
    await expect(page.getByText('Transport ready · Evidence ready')).toBeVisible();
  } catch (error) {
    const alerts = await page.getByRole('alert').allTextContents();
    const known = ['Invalid or unsupported query.', 'Evidence denied or unavailable. No data is displayed.',
      'Transport denied. No data is displayed.', 'Disconnected or response deadline exceeded.',
      'Invalid or incompatible response. No data is displayed.', 'Invalid or unknown explicit study or decision.',
      'Connected fictional server is not configured.', 'Invalid connected selection.'];
    console.log('SF335_BROWSER_STATE', known.find(value => alerts.includes(value)) ?? 'NO_KNOWN_ALERT');
    throw error;
  }
};
async function probeReadiness(page) {
  for (const operation of ['ready', 'status']) {
    const response = await page.request.get('/api/research/v1/' + operation, { headers });
    let code = 'UNRECOGNISED';
    try {
      const body = await response.json();
      const known = ['NOT_CONFIGURED', 'DISCONNECTED', 'TRANSPORT_DENIED', 'INVALID_QUERY',
        'EVIDENCE_UNAVAILABLE', 'INVALID_RESPONSE'];
      if (known.includes(body.code)) code = body.code;
      else if (response.ok()) code = 'SUCCESS';
    } catch {
      // Do not print arbitrary upstream or HTML response content.
    }
    console.log('SF335_MEDIATION', operation, response.status(), code);
    expect(response.status(), 'Actual mediated ' + operation + ': ' + code).toBe(200);
  }
}
const select = async (page, id) => {
  await row(page, id).click();
  await expect(detail(page, id)).toBeVisible();
};
const apply = async (page) => {
  await page.getByRole('button', { name: 'Apply filters' }).click();
  await ready(page);
};
function mutation(action) {
  execFileSync(process.env.SF335_TEST_PYTHON, ['-m', 'scripts.sf335_atlas_fictional_probe', action], {
    cwd: process.env.SF335_TEST_ROOT, stdio: 'pipe',
  });
}
function exact(id, study = 'fixture-study') {
  return '/?' + new URLSearchParams({ mode: 'connected-fictional', study, decision: id });
}

test('connected workflow: actual database, server, browser, projection change and disconnect', async ({ page }) => {
  const pageErrors = [];
  const external = [];
  const connectedReads = [];
  page.on('pageerror', error => pageErrors.push(error.message));
  page.on('request', request => {
    if (!request.url().startsWith('http://127.0.0.1:4173/')) external.push('Unexpected external request');
    if (request.headers()['authorization']) external.push('Browser bearer header');
    if (new URL(request.url()).pathname.startsWith('/api/research/')) connectedReads.push(request.url());
  });
  await probeReadiness(page);
  await page.goto('/');
  await page.getByRole('link', { name: 'Connected fictional research' }).click();
  await ready(page);
  await expect(page.getByText('Unique actionable decisions: 3')).toBeVisible();
  await expect(page.getByText('Exact split decisions: 1')).toBeVisible();
  await expect(page.getByText('Lifecycle candidates (not chart qualified): 2')).toBeVisible();
  await page.getByLabel('Sort', { exact: true }).selectOption('oldest');
  await page.getByLabel('Page size').selectOption('1');
  await apply(page);
  await select(page, first);
  await expect(detail(page, first).getByRole('region', { name: 'Reference OHLC' })).toContainText('TARGET');
  await expect(detail(page, first).getByRole('region', { name: 'Reference OLHC' })).toContainText('STOP');
  await expect(detail(page, first)).toContainText('UNAVAILABLE / UNSUPPORTED');
  await expect(detail(page, first)).toContainText('UNAVAILABLE / NOT_PERSISTED');
  await expect(detail(page, first)).toContainText('WITHHELD / NOT_APPROVED');
  await expect(page.locator('canvas')).toHaveCount(0);
  await page.getByRole('button', { name: 'Next page' }).click();
  await select(page, second);
  await expect(detail(page, second).getByRole('region', { name: 'Reference OHLC' })).toContainText('EXPIRED');
  await expect(detail(page, second).getByRole('region', { name: 'Adverse OHLC' })).toContainText('BLOCKED');
  await page.getByRole('button', { name: 'Next page' }).click();
  await select(page, split);
  await expect(detail(page, split).getByRole('region', { name: 'Adverse OLHC' })).toContainText('CENSORED');

  await page.getByLabel('Category').selectOption('BLOCKED');
  await page.getByLabel('Profile', { exact: true }).selectOption('ADVERSE_RAW');
  await apply(page);
  await expect(row(page, second)).toBeVisible();
  await expect(page.getByText('Matching common decisions: 1 · Page offset: 0')).toBeVisible();
  await page.getByLabel('Category').selectOption('all');
  await page.getByLabel('UTC timestamp search').fill('+00:00');
  await apply(page);
  await expect(page.getByText('Matching common decisions: 3 · Page offset: 0')).toBeVisible();
  await page.getByLabel('UTC timestamp search').fill('');
  await page.getByLabel('From UTC date').fill('2025-11-01');
  await page.getByLabel('To UTC date').fill('2025-11-02');
  await apply(page);
  await expect(page.getByText('No matching decisions.')).toBeVisible();
  await expect(page.getByText('Unique actionable decisions: 3')).toBeVisible();

  await page.goto(exact(first, 'unknown-study'));
  await expect(page.getByRole('alert')).toContainText('Invalid or unknown');
  await expect(page.getByRole('region', { name: 'Connected inventory' })).toHaveCount(0);
  await page.goto(exact('2025-10-31T00:15:00+00:00'));
  await expect(page.getByRole('alert')).toContainText('Evidence denied');
  await page.goto(exact('2026-07-01T00:05:00+00:00'));
  await expect(page.getByRole('alert')).toContainText('Invalid or unknown');
  // The timestamp alone is not a decision identity. No connected read may
  // discover an alias on its behalf, even though this timestamp exists.
  const readsBeforeIncomplete = connectedReads.length;
  await page.goto('/?' + new URLSearchParams({ mode: 'connected-fictional', decision: first }));
  await expect(page.getByRole('alert')).toContainText('Invalid or unknown');
  await expect(page.getByRole('region', { name: 'Connected inventory' })).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'Connected decisions' })).toHaveCount(0);
  await expect(detail(page, first)).toHaveCount(0);
  expect(connectedReads).toHaveLength(readsBeforeIncomplete);
  console.log('SF335_COMPOSITE_IDENTITY_DENIED_WITHOUT_READ');
  await page.goto('/overview?mode=connected-fictional');
  await expect(page.getByRole('alert')).toContainText('Unsupported research mode');
  await page.goto('/?mode=fixture&mode=connected-fictional');
  await expect(page.getByRole('alert')).toContainText('Unsupported research mode');
  await page.goto('/?mode=authentic');
  await expect(page.getByRole('alert')).toContainText('Unsupported research mode');
  await expect(page.locator('canvas')).toHaveCount(0);

  // Delay an actual selected response across a subsequent selection reset.
  await page.goto(mode);
  await ready(page);
  let release;
  const held = new Promise(resolve => { release = resolve; });
  let entered;
  const received = new Promise(resolve => { entered = resolve; });
  await page.route(url => url.pathname === prefix + '/' + first, async route => {
    const response = await route.fetch();
    entered();
    await held;
    await route.fulfill({ response }).catch(() => {});
  });
  await row(page, first).click();
  let interceptionTimeout;
  try {
    await Promise.race([received, new Promise((_, reject) => {
      interceptionTimeout = setTimeout(() => reject(new Error('Selected detail response was not intercepted')), 15000);
    })]);
  } finally {
    clearTimeout(interceptionTimeout);
  }
  await page.getByRole('button', { name: 'Clear requested selection' }).click();
  release();
  await ready(page);
  await expect(detail(page, first)).toHaveCount(0);
  await page.unrouteAll({ behavior: 'wait' });

  await page.getByLabel('Sort', { exact: true }).selectOption('oldest');
  await page.getByLabel('Page size').selectOption('1');
  await apply(page);
  mutation('change');
  await page.getByRole('button', { name: 'Next page' }).click();
  await expect(page.getByText('Continuation invalidated. Returned to the first page; select a decision again.')).toBeVisible();
  await expect(row(page, first)).toBeVisible();
  await select(page, first);
  await expect(detail(page, first).getByRole('region', { name: 'Adverse OHLC' })).toContainText('STOP');

  // Verify the exact mediation boundary and preserve a test-only continuation
  // from the current valid projection for the separately restarted process.
  const denied = await page.request.get(prefix, { headers: { ...headers, Origin: 'https://example.invalid' } });
  expect(denied.status()).toBe(403);
  const response = await page.request.get(prefix + '?sort=oldest&limit=1', { headers });
  expect(response.status()).toBe(200);
  const body = await response.text();
  expect(!body.includes(process.env.SF335_TEST_STUDY)).toBe(true);
  expect(!body.includes(process.env.SF335_TEST_QUALIFICATION)).toBe(true);
  const current = JSON.parse(body);
  expect(current.continuation).toMatch(/^[0-9a-f]{64}$/);
  writeFileSync(process.env.SF335_TEST_CURSOR_FILE, JSON.stringify(current.continuation), { mode: 0o600, flag: 'wx' });

  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
  process.kill(Number(process.env.SF335_TEST_API_PID), 'SIGTERM');
  await page.getByRole('button', { name: 'Revalidate' }).click();
  await expect(page.getByRole('alert')).toContainText('Disconnected');
  await expect(page.getByRole('region', { name: 'Connected inventory' })).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'Connected decisions' })).toHaveCount(0);
  await expect(detail(page, first)).toHaveCount(0);
  expect(pageErrors).toEqual([]);
  expect(external).toEqual([]);
});

test('fresh after restart: prior continuation rejected and isolated DB invalidation clears research', async ({ page }) => {
  await probeReadiness(page);
  const q = new URLSearchParams({ sort: 'oldest', limit: '1', offset: '1', continuation: process.env.SF335_TEST_OLD_CONTINUATION });
  const denied = await page.request.get(prefix + '?' + q, { headers });
  expect(denied.status()).toBe(400);
  expect(await denied.json()).toEqual({ schema: 'sf335-connected-error-v1', code: 'INVALID_QUERY' });
  await page.goto(exact(first));
  await ready(page);
  await expect(detail(page, first)).toBeVisible();
  await expect(page.getByRole('region', { name: 'Connected inventory' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Connected decisions' })).toBeVisible();
  // No manual refresh, navigation, focus or visibility change after invalidation.
  // Measure the real active-browser bound, including the DB mutation itself.
  expect(await page.evaluate(() => document.visibilityState)).toBe('visible');
  const started = Date.now();
  mutation('invalidate');
  await expect(page.getByRole('alert')).toContainText('Evidence denied', {
    timeout: Math.max(1, 15000 - (Date.now() - started)),
  });
  await expect(page.getByRole('region', { name: 'Connected inventory' })).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'Connected decisions' })).toHaveCount(0);
  await expect(detail(page, first)).toHaveCount(0);
  expect(Date.now() - started).toBeLessThanOrEqual(15000);
  console.log('SF335_AUTOMATIC_INVALIDATION_WITHIN_LEASE', Date.now() - started);
});
