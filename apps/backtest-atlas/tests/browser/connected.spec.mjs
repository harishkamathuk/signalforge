import { test, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync } from 'node:fs';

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
    await expect(page.locator('[data-assurance="data"]')).toHaveAttribute('data-tone', 'green');
    await expect(page.locator('[data-assurance="access"]')).toHaveAttribute('data-tone', 'green');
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

test('SF-457 header indicators: visible status, details and non-disruptive background checking', async ({ page }) => {
  await probeReadiness(page);
  await page.goto(mode);
  await ready(page);
  const data = page.locator('[data-assurance="data"]');
  const access = page.locator('[data-assurance="access"]');
  await data.locator('summary').click();
  await expect(data).toContainText('Capability status does not certify full-population child integrity');
  await expect(data).toContainText('Verification scope: FULL');
  await data.locator('summary').click();
  await access.locator('summary').click();
  await expect(access).toContainText('Last check:');
  await access.locator('summary').click();

  let release;
  const held = new Promise(resolve => { release = resolve; });
  await page.route(url => url.pathname === '/api/research/v1/status', async route => {
    await held;
    await route.continue().catch(() => {});
  });
  await expect(data).toHaveAttribute('data-tone', 'amber', { timeout: 14000 });
  await expect(access).toHaveAttribute('data-tone', 'amber');
  release();
  await expect(data).toHaveAttribute('data-tone', 'green');
  await expect(access).toHaveAttribute('data-tone', 'green');
  await page.unrouteAll({ behavior: 'wait' });
});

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
  await expect(page.locator('[data-assurance="data"]')).toHaveAttribute('data-tone', 'red');
  await expect(page.locator('[data-assurance="access"]')).toHaveAttribute('data-tone', 'red');
  await page.locator('[data-assurance="data"] summary').click();
  await expect(page.locator('[data-assurance="data"]')).toContainText('does not distinguish access revocation from evidence invalidation');
  await page.goto(exact('2026-07-01T00:05:00+00:00'));
  await expect(page.getByRole('alert')).toContainText('Invalid or unknown');
  // The timestamp alone is not a decision identity. No connected read may
  // discover an alias on its behalf, even though this timestamp exists.
  const readsBeforeIncomplete = connectedReads.length;
  await page.goto('/?' + new URLSearchParams({ mode: 'connected-fictional', decision: first }));
  await expect(page.getByRole('alert')).toContainText('Invalid or unknown');
  await expect(page.locator('[data-assurance="data"]')).toHaveAttribute('data-tone', 'red');
  await expect(page.locator('[data-assurance="access"]')).toHaveAttribute('data-tone', 'neutral');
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
  await expect(page.locator('[data-assurance="access"]')).toHaveAttribute('data-tone', 'red');
  await expect(page.locator('[data-assurance="data"]')).toHaveAttribute('data-tone', 'red');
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


// The shared fixture is published by the real disposable PostgreSQL probe.
// No mocked response supplies the available chart.
function persistedFixture() {
  const fixture = JSON.parse(readFileSync(
    process.env.SF335_TEST_ROOT + '/tests/fixtures/sf367/chart-v1.json', 'utf8',
  ));
  return { ...fixture, study_id: 'fixture-study' };
}
const chartRoute = key => '/api/research/v2/studies/fixture-study/decisions/' + key + '/chart';
async function actualChart(page, expected) {
  const response = await page.request.get(chartRoute(expected.decision_id), { headers });
  expect(response.status()).toBe(200);
  expect(response.headers()['cache-control']).toBe('no-store, private');
  expect(response.headers()['content-type']).toBe('application/json');
  expect(await response.json()).toStrictEqual(expected);
}
function watchChartBoundary(page) {
  const violations = [];
  page.on('request', request => {
    if (new URL(request.url()).origin !== 'http://127.0.0.1:4173' ||
        request.headers().authorization) violations.push('external request or browser bearer');
  });
  page.on('pageerror', () => violations.push('page error'));
  return violations;
}
async function expectSavedChart(page) {
  const panel = page.getByLabel('Saved decision chart');
  await expect(panel.locator('canvas').first()).toBeVisible();
  await expect(panel.getByLabel('Exact candle')).toContainText(
    'O 100.0000 · H 103.00 · L 98.00 · C 101.00 · Volume UNAVAILABLE',
  );
  await expect(panel).toContainText('SOURCE_QUOTE_UNITS');
  await expect(panel).toContainText('Linear scale');
  return panel;
}
async function expectClearedChart(page) {
  await expect(page.locator('canvas')).toHaveCount(0);
  await expect(page.getByLabel('Saved decision chart')).toHaveCount(0);
}

test('persisted chart workflow: committed chart through actual API and production Atlas', async ({ page }) => {
  const expected = persistedFixture();
  const key = expected.decision_id;
  const violations = watchChartBoundary(page);
  await probeReadiness(page);
  // Observe a successful real browser chart request, without reading its CDP
  // response body across navigation/initial hydration cancellation. Require
  // the rendered result, then independently compare the entire same-origin
  // mediator envelope using Playwright's APIRequestContext (not CDP).
  const [chartResponse] = await Promise.all([
    page.waitForResponse(response =>
      new URL(response.url()).pathname === chartRoute(key) &&
      response.request().method() === 'GET' && response.status() === 200),
    page.goto(exact(key)),
  ]);
  expect(chartResponse.request().headers()['x-sf335-connected']).toBe('1');
  await ready(page);
  const panel = await expectSavedChart(page);
  await actualChart(page, expected);
  for (const [name, outcome] of [['Reference OHLC', 'TARGET'], ['Reference OLHC', 'STOP'],
    ['Adverse OHLC', 'EXPIRED'], ['Adverse OLHC', 'BLOCKED']]) {
    await expect(detail(page, key).getByRole('region', { name })).toContainText(outcome);
    await panel.getByRole('button', { name }).click();
    await expect(panel).toContainText(outcome);
    await expect(panel.locator('canvas').first()).toBeVisible();
    if (outcome === 'BLOCKED') {
      await expect(panel.getByText(/Gross modeled R/)).toHaveCount(0);
    } else {
      await expect(panel.getByText('Gross modeled R · WITHHELD / NOT_APPROVED')).toBeVisible();
    }
  }
  await panel.getByRole('button', { name: 'Reference OHLC' }).click();
  await expect(panel.getByText('100.0000', { exact: true })).toBeVisible();
  await expect(panel.locator('canvas').first()).toBeVisible();
  // SF391 / SF393: unchanged validated chart, catalogue, inventory and local
  // interaction state (actual zoom, non-default scroll, crosshair, filters)
  // must survive 3 completed application-level renewal cycles (>30s total,
  // proving each cycle committed its new 15s lease without remounting).
  const canvas = panel.locator('canvas').first();
  await canvas.evaluate(element => { element.dataset.sf391Continuity = 'original'; });
  const listing = page.getByLabel('Connected decisions');
  await listing.evaluate(element => { element.dataset.sf391Continuity = 'original'; });
  const inventory = page.getByLabel('Connected inventory');
  await inventory.evaluate(element => { element.dataset.sf391Continuity = 'original'; });
  const searchInput = page.getByLabel('UTC timestamp search');
  await searchInput.fill('2025-11');
  const crosshairButton = panel.getByRole('button', { name: 'Toggle crosshair' });
  await crosshairButton.click();
  await expect(crosshairButton).toHaveAttribute('aria-pressed', 'false');
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  const beforeZoom = await canvas.evaluate(element => element.toDataURL());
  const bounds = await canvas.boundingBox();
  if (!bounds) throw new Error('Chart canvas missing');
  await page.mouse.move(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2);
  await page.mouse.wheel(0, -180);
  await page.mouse.move(0, 0);
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  const zoomedCanvas = await canvas.evaluate(element => element.toDataURL());
  expect(zoomedCanvas).not.toBe(beforeZoom);
  await page.evaluate(() => window.scrollTo(0, 240));
  const scrollBefore = await page.evaluate(() => window.scrollY);
  expect(scrollBefore).toBeGreaterThan(0);

  // SF-468: Cycle-specific application renewal completion predicate.
  // Rejects stale green indicators, in-flight amber renewals, non-chart scope,
  // and unverified states without reading CDP response bodies.
  const utcCheckPattern = /^Last check: (\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2}) UTC$/;
  const parseCheckMs = (text) => {
    const m = utcCheckPattern.exec(text);
    return m ? Date.parse(`${m[1]}T${m[2]}Z`) : Number.NaN;
  };
  const selectedChartScope = 'FULL — current snapshot, capability, selected decision and selected chart response checked.';
  const isCycleCommitted = ({ dataTone, accessTone, scopeText, currentCheck, previousCheck }) =>
    dataTone === 'green' &&
    accessTone === 'green' &&
    scopeText.includes(selectedChartScope) &&
    utcCheckPattern.test(currentCheck) &&
    currentCheck > previousCheck;

  // Deterministic negative/positive self-checks proving a prior cycle or green
  // indicator alone cannot falsely satisfy the current cycle.
  const samplePrev = 'Last check: 2026-12-27 09:00:00 UTC';
  const sampleNext = 'Last check: 2026-12-27 09:00:10 UTC';
  expect(isCycleCommitted({ dataTone: 'green', accessTone: 'green', scopeText: selectedChartScope, currentCheck: samplePrev, previousCheck: samplePrev })).toBe(false);
  expect(isCycleCommitted({ dataTone: 'amber', accessTone: 'amber', scopeText: selectedChartScope, currentCheck: sampleNext, previousCheck: samplePrev })).toBe(false);
  expect(isCycleCommitted({ dataTone: 'green', accessTone: 'green', scopeText: 'FULL — current snapshot and capability checked; no selected chart checked.', currentCheck: sampleNext, previousCheck: samplePrev })).toBe(false);
  expect(isCycleCommitted({ dataTone: 'green', accessTone: 'green', scopeText: selectedChartScope, currentCheck: 'Last check: Not currently verified', previousCheck: samplePrev })).toBe(false);
  expect(isCycleCommitted({ dataTone: 'green', accessTone: 'green', scopeText: selectedChartScope, currentCheck: sampleNext, previousCheck: samplePrev })).toBe(true);

  // Read assurance tones, verification scope and timestamp atomically in one
  // browser-side evaluation (no split DOM reads or post-predicate reread).
  const readAssuranceState = () => page.evaluate(() => {
    const dataEl = document.querySelector('[data-assurance="data"]');
    const accessEl = document.querySelector('[data-assurance="access"]');
    const paragraphs = dataEl ? [...dataEl.querySelectorAll('p')].map(p => (p.textContent ?? '').trim()) : [];
    return {
      dataTone: dataEl?.getAttribute('data-tone') ?? '',
      accessTone: accessEl?.getAttribute('data-tone') ?? '',
      scopeText: paragraphs.find(t => t.startsWith('Verification scope: ')) ?? '',
      currentCheck: paragraphs.find(t => t.startsWith('Last check: ')) ?? '',
    };
  });

  const initialState = await readAssuranceState();
  let previousLastCheck = initialState.currentCheck;
  const initialCheckMs = parseCheckMs(previousLastCheck);
  expect(Number.isFinite(initialCheckMs)).toBe(true);
  let previousCheckMs = initialCheckMs;
  const seenChecks = new Set([previousLastCheck]);

  let chartResponsesObserved = 0;
  const countChartResponse = (r) => {
    if (new URL(r.url()).pathname === chartRoute(key) && r.status() === 200) {
      chartResponsesObserved += 1;
    }
  };
  page.on('response', countChartResponse);
  try {
    for (let renewal = 0; renewal < 3; renewal++) {
      const response = await page.waitForResponse(
        r => new URL(r.url()).pathname === chartRoute(key) && r.status() === 200,
        { timeout: 18000 },
      );
      expect(response.status()).toBe(200);
      let matchedCheck = null;
      await expect.poll(async () => {
        const state = await readAssuranceState();
        if (isCycleCommitted({ ...state, previousCheck: previousLastCheck })) {
          matchedCheck = state.currentCheck;
          return matchedCheck;
        }
        return null;
      }, { timeout: 10000 }).not.toBeNull();
      expect(matchedCheck).not.toBeNull();
      const matchedCheckMs = parseCheckMs(matchedCheck);
      expect(Number.isFinite(matchedCheckMs)).toBe(true);
      const stepDeltaMs = matchedCheckMs - previousCheckMs;
      // Each cycle must reflect a single normal ~10s renewal without skipping a cycle.
      expect(stepDeltaMs).toBeGreaterThanOrEqual(7000);
      expect(stepDeltaMs).toBeLessThanOrEqual(15000);
      expect(chartResponsesObserved).toBe(renewal + 1);
      previousLastCheck = matchedCheck;
      previousCheckMs = matchedCheckMs;
      seenChecks.add(matchedCheck);
      await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      await expect(canvas).toHaveAttribute('data-sf391-continuity', 'original');
      await expect(listing).toHaveAttribute('data-sf391-continuity', 'original');
      await expect(inventory).toHaveAttribute('data-sf391-continuity', 'original');
      expect(await canvas.evaluate(element => element.toDataURL())).toBe(zoomedCanvas);
      expect(await page.evaluate(() => window.scrollY)).toBe(scrollBefore);
      await expect(row(page, key)).toHaveAttribute('aria-pressed', 'true');
      await expect(panel.getByRole('button', { name: 'Reference OHLC' })).toHaveAttribute('aria-pressed', 'true');
      await expect(crosshairButton).toHaveAttribute('aria-pressed', 'false');
      await expect(searchInput).toHaveValue('2025-11');
    }
  } finally {
    page.off('response', countChartResponse);
  }
  expect(seenChecks.size).toBe(4);
  expect(chartResponsesObserved).toBe(3);
  // Three distinct ~10s renewals exceed the 15s evidence lease across ~30s total.
  expect(previousCheckMs - initialCheckMs).toBeGreaterThanOrEqual(27000);
  await page.evaluate(() => window.scrollTo(0, 0));
  await crosshairButton.click();
  await searchInput.fill('');
  await expectSavedChart(page);
  console.log('SF391_AUTOMATIC_CHART_CONTINUITY_PASS');
  // Retain only a known fictional chart screenshot, not network traces.
  await page.screenshot({ path: 'sf367-fictional-chart.png', fullPage: true });
  await select(page, second);
  await expect(page.getByText('Saved chart · UNAVAILABLE / NOT_PERSISTED')).toBeVisible();
  await expectClearedChart(page);
  await select(page, split);
  await expect(page.getByText('Saved chart · UNAVAILABLE / UNSUPPORTED')).toBeVisible();
  await expectClearedChart(page);
  await select(page, key);
  await expectSavedChart(page);
  const wrong = await page.request.get('/api/research/v2/studies/wrong-study/decisions/' + key + '/chart', { headers });
  expect(wrong.status()).toBe(503);
  expect(await wrong.json()).toEqual({ schema: 'sf335-connected-error-v1', code: 'EVIDENCE_UNAVAILABLE' });
  const origin = await page.request.get(chartRoute(key), { headers: { ...headers, Origin: 'https://example.invalid' } });
  expect(origin.status()).toBe(403);

  mutation('corrupt-chart');
  await page.getByRole('button', { name: 'Revalidate' }).click();
  await expect(page.getByRole('alert')).toContainText('Evidence denied');
  await expectClearedChart(page);
  await expect(page.getByLabel('Connected inventory')).toHaveCount(0);
  mutation('restore-chart');
  await page.getByRole('button', { name: 'Revalidate' }).click();
  await expectSavedChart(page);
  await actualChart(page, expected);

  // SF-456: verify fail-closed withdrawal, shell/RAG retention, truthful denial
  // banners and valid-200-only recovery for TRANSPORT_DENIED and INVALID_RESPONSE.
  const deniedHeaders = { 'Content-Type': 'application/json', 'Cache-Control': 'no-store, private' };
  await page.route(url => url.pathname === '/api/research/v1/ready', route => route.fulfill({
    status: 403,
    headers: deniedHeaders,
    body: JSON.stringify({ schema: 'sf335-connected-error-v1', code: 'TRANSPORT_DENIED' }),
  }));
  try {
    await page.getByRole('button', { name: 'Revalidate' }).click();
    await expect(page.getByRole('alert')).toContainText(
      'Transport or access denied (403/405). The specific rejection reason is not available. No data is displayed.',
    );
    await expectClearedChart(page);
    await expect(page.getByLabel('Connected inventory')).toHaveCount(0);
    await expect(page.getByRole('navigation', { name: 'Connected workspace navigation' })).toBeVisible();
    await expect(page.getByLabel('Access authority: Unavailable')).toBeVisible();
    await expect(page.getByLabel('Data validity: Not checked')).toBeVisible();
  } finally {
    await page.unrouteAll({ behavior: 'wait' });
  }
  await page.route(url => url.pathname === '/api/research/v1/ready', route => route.fulfill({
    status: 200,
    headers: deniedHeaders,
    body: JSON.stringify({ unexpected: true }),
  }));
  try {
    await page.getByRole('button', { name: 'Revalidate' }).click();
    await expect(page.getByRole('alert')).toContainText('Invalid or incompatible backend response');
    await expectClearedChart(page);
    await expect(page.getByLabel('Connected inventory')).toHaveCount(0);
    await expect(page.getByLabel('Data validity: Unavailable')).toBeVisible();
    await expect(page.getByLabel('Access authority: Unverified')).toBeVisible();
  } finally {
    await page.unrouteAll({ behavior: 'wait' });
  }
  await page.getByRole('button', { name: 'Revalidate' }).click();
  await expectSavedChart(page);
  await expect(page.getByLabel('Data validity: Verified')).toBeVisible();
  await expect(page.getByLabel('Access authority: Verified')).toBeVisible();

  // Hold a real response only for the late-delivery test. All preceding
  // available-chart, screenshot and failure/recovery reads were unmodified.
  await page.getByRole('button', { name: 'Clear requested selection' }).click();
  await ready(page);
  let release;
  const held = new Promise(resolve => { release = resolve; });
  let entered;
  const received = new Promise(resolve => { entered = resolve; });
  await page.route(url => url.pathname === chartRoute(key), async route => {
    try {
      const response = await route.fetch();
      entered();
      await held;
      await route.fulfill({ response });
    } catch {
      // A canceled generation must never revive the chart.
    }
  });
  try {
    await row(page, key).click();
    let timer;
    try {
      await Promise.race([received, new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error('Chart response was not received')), 15000);
      })]);
    } finally { clearTimeout(timer); }
    await page.getByRole('button', { name: 'Clear requested selection' }).click();
    release();
    await ready(page);
    await expectClearedChart(page);
  } finally {
    release();
    await page.unrouteAll({ behavior: 'wait' });
  }
  await select(page, key);
  await expectSavedChart(page);
  process.kill(Number(process.env.SF335_TEST_API_PID), 'SIGTERM');
  await page.getByRole('button', { name: 'Revalidate' }).click();
  await expect(page.getByRole('alert')).toContainText('Disconnected');
  await expectClearedChart(page);
  await expect(page.getByLabel('Connected inventory')).toHaveCount(0);
  expect(violations).toEqual([]);
  console.log('SF367_ACTUAL_CHART_WORKFLOW_PASS');
});

test('persisted chart restart: committed evidence survives restart and automatic revocation clears canvas', async ({ page }) => {
  const expected = persistedFixture();
  const violations = watchChartBoundary(page);
  await actualChart(page, expected);
  await page.goto(exact(expected.decision_id));
  await expectSavedChart(page);
  expect(await page.evaluate(() => document.visibilityState)).toBe('visible');
  const started = Date.now();
  mutation('invalidate');
  await expect(page.getByRole('alert')).toContainText('Evidence denied', {
    timeout: Math.max(1, 15000 - (Date.now() - started)),
  });
  await expectClearedChart(page);
  await expect(page.getByLabel('Connected inventory')).toHaveCount(0);
  await expect(page.getByLabel('Connected decisions')).toHaveCount(0);
  expect(Date.now() - started).toBeLessThanOrEqual(15000);
  expect(violations).toEqual([]);
  console.log('SF367_CHART_AUTOMATIC_INVALIDATION_WITHIN_LEASE', Date.now() - started);
});
