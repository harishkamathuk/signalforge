import { test, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';

const fixture = JSON.parse(readFileSync(process.env.ATLAS_ROOT + '/../../tests/fixtures/sf367/chart-v1.json', 'utf8'));
const { chart, decision_id, study_id, ...base } = fixture;
const common = { ...base, data_mode: 'AUTHENTIC' };
const v1 = { ...common, schema: 'sf-research-api-v1' };
const unavailable = { status: 'UNAVAILABLE', reason_code: 'NOT_PERSISTED' };
const keys = Object.entries(chart.view.lanes).flatMap(([profile, group]) => Object.keys(group).map(path => ({ profile, path })));
const scenarios = keys.map(key => {
  const lane = chart.view.lanes[key.profile][key.path];
  return { ...key, membership: lane.membership, category: lane.state === 'CLOSED' ? lane.reason : lane.state };
});
const decision = { decision_id, decision_end_utc: decision_id, scenarios };
const prefix = '/v1/studies/' + study_id;
const packets = {
  '/v1/ready': { schema: 'sf335-backend-ready-v1' },
  '/v1/status': { ...v1, ready: true, chart: false, economics: false, max_page_size: 100, sort: ['newest', 'oldest'], cache_ttl_ms: 0 },
  '/v1/studies': { ...v1, studies: [{ study_id, unique_actionable: 1, scenarios: keys, metadata_availability: unavailable,
    strategy_id: 'btc_momentum_baseline_v0', strategy_version: '0.1.0-experimental',
    is_start: '2025-10-31T00:00:00+00:00', is_end: '2026-07-01T00:00:00+00:00' }] },
  [prefix + '/inventory']: { ...v1, study_id, inventory: { schema: 'sf335-research-inventory-v1', window: 'IS',
    execution_valid: false, certainty: 'SCENARIO_CONDITIONED', unique_actionable: 1, exact_split_decisions: 0,
    lifecycle_candidates_not_chart_qualified: 1, scenarios: keys.map((key, i) => {
      const category = scenarios[i].category;
      return { ...key, actionable: 1, created: Number(category !== 'BLOCKED'), completed_modeled: Number(['TARGET', 'STOP'].includes(category)),
        blocked: 0, target: 0, stop: 0, expired: 0, censored: 0, unsupported: 0, [category.toLowerCase()]: 1 };
    }) } },
  [prefix + '/decisions']: { ...v1, study_id, decisions: [decision], total: 1, limit: 50, offset: 0, has_more: false, next_offset: null, continuation: null },
  [prefix + '/decisions/' + decision_id]: { ...v1, study_id, decision, detailed_lifecycle: unavailable,
    economics: { status: 'WITHHELD', reason_code: 'NOT_APPROVED' }, chart: { status: 'UNAVAILABLE', reason_code: 'UNSUPPORTED' } },
  '/v2/chart/status': { ...common, study_id, ready: true, chart_supported: true, cache_ttl_ms: 0 },
};
const selected = '/v2/studies/' + study_id + '/decisions/' + decision_id + '/chart';

test('synthetic locked shell, exact chart, selection and fail-closed refresh', async ({ page }) => {
  const violations = [];
  const token = 'a'.repeat(64);
  let current = { ...common, study_id, decision_id, chart };
  page.on('request', r => {
    if (new URL(r.url()).origin !== 'http://127.0.0.1:4173' || r.headers().authorization ||
        JSON.stringify(r.headers()).includes(token)) violations.push('external or credential');
  });
  page.on('pageerror', () => violations.push('page error'));
  await page.addInitScript(() => {
    window.reportCount = 0;
    window.__lovableEvents = { captureException: () => window.reportCount++ };
    window.__lovableReportRuntimeError = () => window.reportCount++;
    document.addEventListener('securitypolicyviolation', () => window.reportCount++);
  });
  await page.route('**/api/research/**', route => {
    const path = new URL(route.request().url()).pathname.slice('/api/research'.length);
    if (route.request().headers()['x-sf335-connected'] !== 'authentic') violations.push('mode');
    return route.fulfill({ json: path === selected ? current : packets[path], headers: { 'cache-control': 'no-store, private' } });
  });
  for (const path of ['/', '/overview', '/?mode=fixture', '/?mode=connected-fictional', '/?mode=connected-authentic&mode=fixture']) {
    expect((await page.request.get(path)).status()).toBe(403);
  }
  const response = await page.goto('/?' + new URLSearchParams({ mode: 'connected-authentic', study: study_id, decision: decision_id }));
  expect(response.headers()['content-security-policy']).toContain("script-src 'self' 'nonce-");
  expect(response.headers()['content-security-policy']).toContain("frame-src 'none'");
  expect(response.headers()['referrer-policy']).toBe('no-referrer');
  const html = await response.text();
  const asset = await page.request.get(await page.locator('link[rel=stylesheet]').first().getAttribute('href'));
  expect(asset.headers()['cache-control']).toBe('no-store, private');
  expect(asset.headers()['content-security-policy']).toContain("connect-src 'self'");
  expect(asset.headers()['content-security-policy']).toContain("frame-src 'none'");
  const api = await page.request.get('/api/research/v2/chart/status', { headers: { 'x-sf335-connected': '1' } });
  expect(api.status()).toBe(403);
  expect(api.headers()['cache-control']).toBe('no-store, private');
  expect(api.headers()['content-security-policy']).toContain("worker-src 'none'");
  expect(api.headers()['content-security-policy']).toContain("frame-src 'none'");
  for (const secret of [token, study_id, decision_id, '100.0000', '__lovable']) expect(html).not.toContain(secret);
  const panel = page.getByLabel('Saved decision chart');
  await expect(panel.locator('canvas').first()).toBeVisible();
  const tfGroup = panel.getByRole('group', { name: 'Chart timeframe' });
  await expect(tfGroup.getByRole('button', { name: '5m Strategy' })).toHaveAttribute('aria-pressed', 'true');
  await expect(tfGroup.getByRole('button', { name: '1m Execution' })).toHaveAttribute('aria-pressed', 'false');
  await expect(panel.getByText('Derived 5m strategy candles')).toBeVisible();
  await expect(panel.getByText(/2 completed 5m candles admitted \(signal, 1 post-decision lifecycle\)/)).toBeVisible();
  await expect(panel.getByText(/No pre-signal 5m history in admitted context/)).toBeVisible();
  await expect(panel.getByText(/Omitted incomplete trailing interval \[2026-01-01T00:10:00\+00:00 – 2026-01-01T00:15:00\+00:00\) \(1\/5m admitted\)/)).toBeVisible();
  await expect(panel.getByLabel('Exact candle')).toContainText(
    '5m Signal candle [2026-01-01T00:00:00+00:00 – 2026-01-01T00:05:00+00:00) · Available 2026-01-01T00:05:00+00:00 · O 100.0000 · H 103.00 · L 98.00 · C 101.00 · Volume UNAVAILABLE',
  );
  await tfGroup.getByRole('button', { name: '1m Execution' }).click();
  await expect(panel.getByRole('button', { name: '1m Execution' })).toHaveAttribute('aria-pressed', 'true');
  await expect(panel.getByText('Observed 1m candles')).toBeVisible();
  await expect(panel.locator('canvas').first()).toBeVisible();
  await panel.getByRole('button', { name: '5m Strategy' }).click();
  await expect(panel.getByRole('button', { name: '5m Strategy' })).toHaveAttribute('aria-pressed', 'true');
  await expect(panel.getByText('Derived 5m strategy candles')).toBeVisible();
  await expect(panel.locator('canvas').first()).toBeVisible();
  for (const [name, outcome] of [['Reference OHLC', 'TARGET'], ['Reference OLHC', 'STOP'], ['Adverse OHLC', 'EXPIRED'], ['Adverse OLHC', 'BLOCKED']]) {
    await panel.getByRole('button', { name }).click();
    await expect(panel).toContainText(outcome);
    await expect(panel.locator('canvas').first()).toBeVisible();
    await expect(panel.getByText(/Gross modeled R/)).toHaveCount(outcome === 'BLOCKED' ? 0 : 1);
  }
  await page.setViewportSize({ width: 375, height: 812 });
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  // SF-485 AC-R4: terminal event in omitted incomplete trailing interval surfaces in callout.
  const omittedTailChart = structuredClone(chart);
  omittedTailChart.view.lanes.REFERENCE_RAW.BTC_OHLC_PATH_V1.exit_bucket = '2026-01-01T00:10:00+00:00';
  omittedTailChart.view.lanes.REFERENCE_RAW.BTC_OHLC_PATH_V1.terminal_event_bucket = '2026-01-01T00:10:00+00:00';
  current = { ...current, chart: omittedTailChart };
  await panel.getByRole('button', { name: 'Reference OHLC' }).click();
  await page.getByRole('button', { name: 'Revalidate' }).click();
  await expect(panel.getByLabel('Omitted-interval lifecycle events')).toContainText('Modeled exit (TARGET): 2026-01-01T00:10:00+00:00');
  await expect(panel.getByLabel('Omitted-interval lifecycle events')).toContainText('(1/5m admitted)');
  current = { ...current, chart: unavailable };
  await page.getByRole('button', { name: 'Revalidate' }).click();
  await expect(page.getByText('Saved chart · UNAVAILABLE / NOT_PERSISTED')).toBeVisible();
  await expect(page.locator('canvas')).toHaveCount(0);
  current = { ...current, chart };
  await page.getByRole('button', { name: 'Revalidate' }).click();
  await expect(panel.locator('canvas').first()).toBeVisible();
  await page.getByRole('button', { name: 'Clear requested selection' }).click();
  await expect(page.locator('canvas')).toHaveCount(0);
  await page.getByRole('button', { name: 'Select connected decision ' + decision_id }).click();
  await expect(panel.locator('canvas').first()).toBeVisible();
  const mismatched = structuredClone(chart);
  mismatched.view.lanes.REFERENCE_RAW.BTC_OHLC_PATH_V1.reason = 'STOP';
  current = { ...current, chart: mismatched };
  await page.getByRole('button', { name: 'Revalidate' }).click();
  await expect(page.getByRole('alert')).toContainText('Invalid or incompatible');
  await expect(page.locator('canvas')).toHaveCount(0);
  current = { ...current, chart, data_mode: 'FICTIONAL' };
  await page.getByRole('button', { name: 'Revalidate' }).click();
  await expect(page.getByRole('alert')).toContainText('Invalid or incompatible');
  await expect(page.getByLabel('Connected inventory')).toHaveCount(0);
  expect(await page.evaluate(() => [window.reportCount, localStorage.length, sessionStorage.length])).toEqual([0, 0, 0]);
  expect(violations).toEqual([]);
});

// REV394-F01: real production SSR with an exact server-side LOCAL opt-in.
// All chart responses are synthetic and fulfilled inside Playwright; no private research bytes.
test('SF391 LOCAL timing survives authentic SSR hydration; default and URL overrides fail closed', async ({ page }) => {
  const token = 'a'.repeat(64);
  const selectedUrl = '/?' + new URLSearchParams({ mode: 'connected-authentic', study: study_id, decision: decision_id });
  const marker = 'owner-private-v1';
  const chartPath = '/api/research/v2/studies/' + study_id + '/decisions/' + decision_id + '/chart';
  const [shell, bypass] = await Promise.all([
    page.request.get(selectedUrl),
    page.request.get('/?mode=connected-authentic&timing=9999999999'),
  ]);
  expect(shell.status()).toBe(200);
  expect(await shell.text()).toContain('data-sf335-local-timing="' + marker + '"');
  expect(bypass.status()).toBe(403);
  const violations = [];
  page.on('request', r => {
    if (new URL(r.url()).origin !== 'http://127.0.0.1:4173' || r.headers().authorization ||
      JSON.stringify(r.headers()).includes(token)) violations.push('external or credential');
  });
  let release;
  const pending = new Promise(resolve => { release = resolve; });
  let entered;
  const observed = new Promise(resolve => { entered = resolve; });
  let completed = false;
  await page.route('**/api/research/**', async route => {
    const path = new URL(route.request().url()).pathname.slice('/api/research'.length);
    if (route.request().headers()['x-sf335-connected'] !== 'authentic') violations.push('incorrect mode');
    if (route.request().url().includes(chartPath)) {
      entered();
      await pending;
    }
    await route.fulfill({ json: path === selected ? { ...common, study_id, decision_id, chart } : packets[path],
      headers: { 'cache-control': 'no-store, private' } }).catch(() => {});
    if (path === selected) completed = true;
  });
  try {
    const documentResponse = await page.goto(selectedUrl);
    expect(documentResponse.status()).toBe(200);
    await observed;
    expect(await page.evaluate(() => document.documentElement.getAttribute('data-sf335-local-timing'))).toBe(marker);
    // Real browser request remains pending across the old 15s deadline.
    await page.waitForTimeout(16_250);
    expect(completed).toBe(false);
    expect(await page.evaluate(() => document.documentElement.getAttribute('data-sf335-local-timing'))).toBe(marker);
    expect(await page.getByLabel('Saved decision chart').count()).toBe(0);
    release();
    await expect(page.getByLabel('Saved decision chart').locator('canvas').first()).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.getAttribute('data-sf335-local-timing'))).toBe(marker);
    expect(violations).toEqual([]);
    expect(await page.evaluate(() => [localStorage.length, sessionStorage.length])).toEqual([0, 0]);
  } finally {
    release();
    await page.unrouteAll({ behavior: 'wait' });
  }
});

// SF-450 (REV-04): qualified 5m Strategy default, standard-timing (10s/15s)
// automatic renewal continuity using SF-468's accepted cycle-completion
// predicate, 5m/1m switching and fail-closed withdrawal.
test('SF450 qualified 5m Strategy default, standard-timing renewal continuity, switching and withdrawal', async ({ page }) => {
  const selectedUrl = '/?' + new URLSearchParams({ mode: 'connected-authentic', study: study_id, decision: decision_id });
  const chartPath = '/api/research' + selected;
  let denyReady = false;

  // Strip the chart.config.mjs LOCAL timing marker from the SSR document only
  // for this test so the real production client runs under standard 10s/15s timing.
  await page.route(url => url.pathname === '/' && url.searchParams.get('mode') === 'connected-authentic', async route => {
    const response = await route.fetch();
    const html = (await response.text()).replace(' data-sf335-local-timing="owner-private-v1"', '');
    await route.fulfill({ response, body: html });
  });
  await page.route('**/api/research/**', route => {
    const path = new URL(route.request().url()).pathname.slice('/api/research'.length);
    if (denyReady && path === '/v1/ready') {
      return route.fulfill({
        status: 503,
        json: { schema: 'sf335-connected-error-v1', code: 'EVIDENCE_UNAVAILABLE' },
        headers: { 'cache-control': 'no-store, private' },
      });
    }
    return route.fulfill({
      json: path === selected ? { ...common, study_id, decision_id, chart } : packets[path],
      headers: { 'cache-control': 'no-store, private' },
    });
  });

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

  try {
    await page.goto(selectedUrl);
    expect(await page.evaluate(() => document.documentElement.getAttribute('data-sf335-local-timing'))).toBeNull();

    const panel = page.getByLabel('Saved decision chart');
    const canvas5m = panel.locator('canvas').first();
    await expect(canvas5m).toBeVisible();
    const tfGroup = panel.getByRole('group', { name: 'Chart timeframe' });
    await expect(tfGroup.getByRole('button', { name: '5m Strategy' })).toHaveAttribute('aria-pressed', 'true');
    await expect(panel.getByText('Derived 5m strategy candles')).toBeVisible();
    await expect(panel.getByText(/2 completed 5m candles admitted \(signal, 1 post-decision lifecycle\)/)).toBeVisible();
    await expect(panel.getByLabel('Exact candle')).toContainText(
      '5m Signal candle [2026-01-01T00:00:00+00:00 – 2026-01-01T00:05:00+00:00) · Available 2026-01-01T00:05:00+00:00',
    );

    await canvas5m.evaluate(el => { el.dataset.sf450Continuity = 'original'; });
    const initialState = await readAssuranceState();
    const initialCheck = initialState.currentCheck;
    const initialCheckMs = parseCheckMs(initialCheck);
    expect(Number.isFinite(initialCheckMs)).toBe(true);

    let chartResponsesObserved = 0;
    const countChartResponse = (r) => {
      if (new URL(r.url()).pathname === chartPath && r.status() === 200) chartResponsesObserved += 1;
    };
    page.on('response', countChartResponse);
    try {
      const response = await page.waitForResponse(
        r => new URL(r.url()).pathname === chartPath && r.status() === 200,
        { timeout: 18000 },
      );
      expect(response.status()).toBe(200);
      let matchedCheck = null;
      await expect.poll(async () => {
        const state = await readAssuranceState();
        if (isCycleCommitted({ ...state, previousCheck: initialCheck })) {
          matchedCheck = state.currentCheck;
          return matchedCheck;
        }
        return null;
      }, { timeout: 10000 }).not.toBeNull();
      const matchedCheckMs = parseCheckMs(matchedCheck);
      expect(matchedCheckMs - initialCheckMs).toBeGreaterThanOrEqual(7000);
      expect(matchedCheckMs - initialCheckMs).toBeLessThanOrEqual(15000);
      expect(chartResponsesObserved).toBe(1);
    } finally {
      page.off('response', countChartResponse);
    }

    await expect(canvas5m).toHaveAttribute('data-sf450-continuity', 'original');
    await expect(tfGroup.getByRole('button', { name: '5m Strategy' })).toHaveAttribute('aria-pressed', 'true');

    // Switch 5m Strategy -> 1m Execution -> 5m Strategy with real-chart zoom & reset (SF-485 C2).
    const pageErrors = [];
    page.on('pageerror', err => pageErrors.push(String(err)));
    await panel.getByRole('button', { name: 'Zoom in' }).click();
    await tfGroup.getByRole('button', { name: '1m Execution' }).click();
    await expect(panel.getByRole('button', { name: '1m Execution' })).toHaveAttribute('aria-pressed', 'true');
    await expect(panel.getByText('Observed 1m candles')).toBeVisible();
    await expect(panel.locator('canvas').first()).toBeVisible();
    await panel.getByRole('button', { name: 'Zoom in' }).click();
    await panel.getByRole('button', { name: '5m Strategy' }).click();
    await expect(panel.getByRole('button', { name: '5m Strategy' })).toHaveAttribute('aria-pressed', 'true');
    await expect(panel.getByText('Derived 5m strategy candles')).toBeVisible();
    await expect(panel.locator('canvas').first()).toBeVisible();
    await panel.getByRole('button', { name: 'Reset chart' }).click();
    await expect(panel.locator('canvas').first()).toBeVisible();
    expect(pageErrors).toEqual([]);

    // Fail-closed withdrawal on 503 EVIDENCE_UNAVAILABLE.
    denyReady = true;
    await page.getByRole('button', { name: 'Revalidate' }).click();
    await expect(page.getByRole('alert')).toContainText('Evidence denied or unavailable (503)');
    await expect(page.locator('canvas')).toHaveCount(0);
    await expect(page.getByLabel('Connected inventory')).toHaveCount(0);
    await expect(page.getByRole('navigation', { name: 'Connected workspace navigation' })).toBeVisible();
  } finally {
    await page.unrouteAll({ behavior: 'wait' });
  }
});

// SF-485 (REV03): discriminating real-chart browser proof that a zoomed visible
// UTC time range on 5m Strategy is preserved across a representable 5m -> 1m
// switch (narrower than Reset chart's full fitContent span) without debug hooks.
test('SF485 real-chart C2 preserves zoomed visible UTC range across representable 5m to 1m switch', async ({ page }) => {
  const extDecisionId = '2026-01-01T09:00:00+00:00';
  const extStartMs = Date.parse('2026-01-01T08:55:00+00:00');
  const extCandles = Array.from({ length: 40 }, (_, i) => ({
    bucket_start: new Date(extStartMs + i * 60_000).toISOString().replace('.000Z', '+00:00'),
    open: `${100 + i}.00`,
    high: `${102 + i}.50`,
    low: `${98 + i}.50`,
    close: `${101 + i}.00`,
    volume: null,
  }));
  const extChart = structuredClone(chart);
  extChart.view.decision.signal_interval_start = '2026-01-01T08:55:00+00:00';
  extChart.view.decision.signal_interval_end = extDecisionId;
  extChart.view.candles = extCandles;
  for (const profile of ['REFERENCE_RAW', 'ADVERSE_RAW']) {
    for (const path of ['BTC_OHLC_PATH_V1', 'BTC_OLHC_PATH_V1']) {
      const lane = extChart.view.lanes[profile][path];
      if (lane.membership !== 'CREATED') continue;
      lane.valid_until_boundary = '2026-01-01T09:05:00+00:00';
      if (lane.state === 'CLOSED') {
        lane.entry_bucket = '2026-01-01T09:02:00+00:00';
        lane.exit_bucket = '2026-01-01T09:34:00+00:00';
        lane.terminal_event_bucket = '2026-01-01T09:34:00+00:00';
      } else {
        lane.terminal_event_bucket = '2026-01-01T09:05:00+00:00';
      }
    }
  }
  const extDecision = { decision_id: extDecisionId, decision_end_utc: extDecisionId, scenarios };
  const extChartPath = '/v2/studies/' + study_id + '/decisions/' + extDecisionId + '/chart';
  const extPackets = {
    ...packets,
    [prefix + '/decisions']: { ...packets[prefix + '/decisions'], decisions: [extDecision] },
    [prefix + '/decisions/' + extDecisionId]: { ...packets[prefix + '/decisions/' + decision_id], decision: extDecision },
  };
  const pageErrors = [];
  page.on('pageerror', err => pageErrors.push(String(err)));
  await page.route('**/api/research/**', route => {
    const path = new URL(route.request().url()).pathname.slice('/api/research'.length);
    return route.fulfill({
      json: path === extChartPath ? { ...common, study_id, decision_id: extDecisionId, chart: extChart } : extPackets[path],
      headers: { 'cache-control': 'no-store, private' },
    });
  });

  const probeEdgeTimestamp = async (panel, fractionX) => {
    const box = await panel.locator('.price-canvas').boundingBox();
    expect(box).not.toBeNull();
    const x = box.x + Math.round(box.width * fractionX);
    const y = box.y + Math.round(box.height * 0.45);
    await page.mouse.move(x, y, { steps: 3 });
    const text = await panel.getByLabel('Exact candle').textContent();
    const m = /2026-01-01T\d{2}:\d{2}:00\+00:00/.exec(text ?? '');
    expect(m).not.toBeNull();
    return Date.parse(m[0]);
  };

  try {
    await page.goto('/?' + new URLSearchParams({ mode: 'connected-authentic', study: study_id, decision: extDecisionId }));
    const panel = page.getByLabel('Saved decision chart');
    await expect(panel.locator('canvas').first()).toBeVisible();
    await expect(panel.getByText(/8 completed 5m candles admitted \(signal, 7 post-decision lifecycle\)/)).toBeVisible();

    // Zoom in 4x on 5m Strategy (narrowing viewport around the middle of the 8-bar series).
    const zoomIn = panel.getByRole('button', { name: 'Zoom in' });
    for (let i = 0; i < 4; i++) {
      await zoomIn.click();
    }

    // Switch 5m Strategy -> 1m Execution and probe visible left/right edge timestamps via real crosshair hover.
    await panel.getByRole('button', { name: '1m Execution' }).click();
    await expect(panel.getByText('Observed 1m candles')).toBeVisible();
    await expect(panel.locator('canvas').first()).toBeVisible();
    const preservedLeftMs = await probeEdgeTimestamp(panel, 0.12);
    const preservedRightMs = await probeEdgeTimestamp(panel, 0.78);
    const preservedSpanMs = preservedRightMs - preservedLeftMs;
    expect(preservedSpanMs).toBeGreaterThan(0);

    // Reset chart restores full fitContent() span across all 40 1m bars.
    await panel.getByRole('button', { name: 'Reset chart' }).click();
    const resetLeftMs = await probeEdgeTimestamp(panel, 0.12);
    const resetRightMs = await probeEdgeTimestamp(panel, 0.78);
    const resetSpanMs = resetRightMs - resetLeftMs;

    // Discriminating assertion: preserved 1m viewport after 5m zoom must be strictly narrower than Reset fitContent().
    expect(preservedLeftMs).toBeGreaterThan(resetLeftMs);
    expect(preservedRightMs).toBeLessThan(resetRightMs);
    expect(preservedSpanMs).toBeLessThan(resetSpanMs);
    expect(pageErrors).toEqual([]);
  } finally {
    await page.unrouteAll({ behavior: 'wait' });
  }
});

test('SF-514 decision-level gross modeled R: exact display, zero extra requests, and fail-closed withdrawal', async ({ page }) => {
  const sf514Chart = structuredClone(chart);
  sf514Chart.view.lanes.REFERENCE_RAW.BTC_OHLC_PATH_V1.r = { status: 'SAVED', value: '1.50' };
  sf514Chart.view.lanes.REFERENCE_RAW.BTC_OLHC_PATH_V1.r = { status: 'SAVED', value: '-1E-7' };
  sf514Chart.view.lanes.ADVERSE_RAW.BTC_OHLC_PATH_V1.r = { status: 'NOT_APPLICABLE', reason_code: 'NO_FILL' };

  const current = { ...common, study_id, decision_id, chart: sf514Chart };
  let failClosed = false;
  const apiRequests = [];
  const pageErrors = [];
  page.on('pageerror', err => pageErrors.push(String(err)));

  await page.route('**/api/research/**', route => {
    const path = new URL(route.request().url()).pathname.slice('/api/research'.length);
    apiRequests.push(path);
    if (failClosed) {
      return route.fulfill({
        status: 503,
        json: {
          schema: path.startsWith('/v2/') ? 'sf-research-chart-v2' : 'sf-research-api-v1',
          code: 'EVIDENCE_UNAVAILABLE',
        },
        headers: { 'cache-control': 'no-store, private' },
      });
    }
    return route.fulfill({
      json: path === selected ? current : packets[path],
      headers: { 'cache-control': 'no-store, private' },
    });
  });

  try {
    await page.goto('/?' + new URLSearchParams({ mode: 'connected-authentic', study: study_id, decision: decision_id }));
    const panel = page.getByLabel('Saved decision chart');
    await expect(panel.locator('canvas').first()).toBeVisible();

    // Exact saved R strings and truthful non-fill state render per lane with mandatory caveat.
    const grid = panel.getByLabel('Four-scenario comparison');
    await expect(grid.getByText('1.50R', { exact: true })).toBeVisible();
    await expect(grid.getByText('-1E-7R', { exact: true })).toBeVisible();
    await expect(panel.getByText('Gross modeled R · 1.50')).toBeVisible();
    await expect(panel.getByText(/Before costs · scenario-conditioned · execution validity not established/)).toBeVisible();

    await grid.getByRole('button', { name: 'Reference OLHC' }).click();
    await expect(panel.getByText('Gross modeled R · -1E-7')).toBeVisible();

    await grid.getByRole('button', { name: 'Adverse OHLC' }).click();
    await expect(panel.getByText('Gross modeled R · NOT_APPLICABLE / NO_FILL')).toBeVisible();

    // Zero extra API requests: no /economics endpoint calls, only existing chart request.
    expect(apiRequests.filter(p => p.includes('/economics'))).toHaveLength(0);
    expect(apiRequests.filter(p => p === selected)).toHaveLength(1);

    // Fail-closed withdrawal (503) clears all displayed individual R values completely.
    failClosed = true;
    await page.getByRole('button', { name: 'Revalidate' }).click();
    await expect(page.getByRole('alert')).toContainText('503');
    await expect(page.getByText('1.50R')).toHaveCount(0);
    await expect(page.getByText('-1E-7R')).toHaveCount(0);
    await expect(page.getByText(/Gross modeled R/)).toHaveCount(0);
    expect(pageErrors).toEqual([]);
  } finally {
    await page.unrouteAll({ behavior: 'wait' });
  }
});
