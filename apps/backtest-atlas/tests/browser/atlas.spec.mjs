import { test, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';

const chartNotice = readFileSync(`${process.env.ATLAS_ROOT}/licenses/lightweight-charts-NOTICE.txt`, 'utf8');

for (const viewport of [{ width: 1440, height: 1000 }, { width: 375, height: 812 }]) {
  test(`chart attribution is readable and linked at ${viewport.width}px`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.goto('/');
    await expectChart(page);
    const notice = page.getByLabel('Chart attribution');
    await expect(notice).toHaveText(chartNotice);
    await notice.scrollIntoViewIfNeeded();
    await expect(notice).toBeInViewport({ ratio: 1 });
    const layout = await notice.evaluate((element) => {
      const bounds = element.getBoundingClientRect();
      return { left: bounds.left, right: bounds.right, width: innerWidth,
        fits: element.scrollWidth <= element.clientWidth,
        fontSize: parseFloat(getComputedStyle(element).fontSize) };
    });
    expect(layout.left).toBeGreaterThanOrEqual(0);
    expect(layout.right).toBeLessThanOrEqual(layout.width);
    expect(layout.fits).toBe(true);
    expect(layout.fontSize).toBeGreaterThanOrEqual(12);
    const link = chart(page).getByRole('link', { name: /TradingView/i });
    await expect(link).toHaveAttribute('href', /^https:\/\/www\.tradingview\.com\//);
    await link.scrollIntoViewIfNeeded();
    await expect(link).toBeInViewport({ ratio: 1 });
    await link.click({ trial: true });
    await link.focus();
    await expect(link).toBeFocused();
  });
}

const rows = (page) => page.getByRole('button', { name: /^Select decision / });
const detail = (page, id) => page.getByRole('article', { name: `Decision ${id} detail` });
const chart = (page) => page.getByTestId('price-chart');
const scenario = (page, label) => page.getByRole('button', { name: `View ${label}` });

async function expectChart(page) {
  await expect(chart(page)).toBeVisible();
  // Require real, non-uniform raster content in a chart canvas, not merely a div.
  await expect.poll(() => chart(page).locator('canvas').evaluateAll((canvases) =>
    canvases.some((canvas) => {
      const ctx = canvas.getContext('2d');
      if (!ctx || canvas.width < 100 || canvas.height < 80) return false;
      const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
      const colors = new Set();
      for (let i = 0; i < pixels.length; i += 4) {
        if (pixels[i + 3] > 0) colors.add(`${pixels[i]},${pixels[i + 1]},${pixels[i + 2]}`);
        if (colors.size > 12) return true;
      }
      return false;
    }))).toBe(true);
  await expect(page.getByText('Chart could not load.', { exact: true })).toHaveCount(0);
}

const errors = new WeakMap();
test.beforeEach(({ page }) => {
  const found = [];
  errors.set(page, found);
  page.on('pageerror', (error) => found.push(error.message));
  page.on('console', (message) => {
    if (message.type() === 'error') found.push(message.text());
  });
});
test.afterEach(async ({ page }, info) => {
  const found = errors.get(page) ?? [];
  await info.attach('browser-errors', { body: JSON.stringify(found, null, 2), contentType: 'application/json' });
  expect(found).toEqual([]);
});

test('decision inventory, selection, sorting, filtering and recovery', async ({ page }, info) => {
  const response = await page.goto('/');
  expect(response?.ok()).toBe(true);
  await expect(rows(page)).toHaveCount(24);
  await expect(detail(page, 'S02')).toBeVisible();
  await expectChart(page);
  await page.screenshot({ path: info.outputPath('desktop-inventory.png'), fullPage: true });
  await page.getByRole('button', { name: 'Next decision' }).click();
  await expect(page.getByRole('button', { name: 'Select decision S02' })).toHaveAttribute('aria-pressed', 'false');
  await page.getByRole('button', { name: 'Previous decision' }).click();
  await expect(detail(page, 'S02')).toBeVisible();
  await page.getByLabel('Sort decisions').selectOption('oldest');
  await expect(rows(page).first()).toHaveAccessibleName('Select decision D-001');
  await page.getByLabel('Filter outcome').selectOption('TARGET');
  await expect(rows(page)).toHaveCount(8);
  await page.getByLabel('Filter scenario').selectOption('reference-olhc');
  await expect(rows(page)).toHaveCount(0);
  await expect(page.getByText('No matching decisions')).toBeVisible();
  await expect(chart(page)).toHaveCount(0);
  await page.getByRole('button', { name: 'Clear filters' }).click();
  await expect(rows(page)).toHaveCount(24);
  await page.getByLabel('Search decisions').fill('S01');
  await expect(rows(page)).toHaveCount(1);
  await expect(detail(page, 'S01')).toBeVisible();
  await page.getByLabel('Search decisions').fill('no-such-decision');
  await expect(page.getByText('No matching decisions')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Next decision' })).toBeDisabled();
  await page.getByRole('button', { name: 'Clear filters' }).click();
  await expect(rows(page)).toHaveCount(24);
});

test('all four scenarios render real chart and correct outcome', async ({ page }, info) => {
  await page.goto('/?case=S02');
  const timeline = page.getByRole('region', { name: 'Decision timeline' });
  for (const [label, outcome, value] of [
    ['Reference OHLC', 'Target hit', '+1.5R'],
    ['Reference OLHC', 'Stopped out', '−1R'],
    ['Adverse OHLC', 'Target hit', 'Unavailable'],
    ['Adverse OLHC', 'Stopped out', 'Unavailable'],
  ]) {
    const button = scenario(page, label);
    await button.click();
    await expect(button).toHaveAttribute('aria-pressed', 'true');
    await expect(button).toContainText(outcome);
    await expect(button).toContainText(value);
    await expect(page.getByRole('region', { name: 'BTC / USD' })).toContainText(label);
    await expect(timeline).toContainText(outcome === 'Target hit' ? 'Target hit' : 'Stop hit');
    await expectChart(page);
    await page.screenshot({ path: info.outputPath(`S02-${label.replaceAll(' ', '-')}.png`), fullPage: true });
  }
  const raster = () => chart(page).locator('canvas').evaluateAll((nodes) => nodes.map((node) => node.toDataURL()).join('|'));
  await page.getByRole('button', { name: 'Fit all candles' }).click();
  const before = await raster();
  await page.getByRole('button', { name: 'Zoom in' }).click();
  await expect.poll(raster).not.toBe(before);
  await page.getByRole('button', { name: 'Zoom out' }).click();
  await page.getByRole('button', { name: 'Reset chart' }).click();
  await page.getByRole('button', { name: 'Toggle crosshair' }).click();
  await expect(page.getByRole('button', { name: 'Toggle crosshair' })).toHaveAttribute('aria-pressed', 'false');
  await expectChart(page);
});

test('legacy links, no-entry states and unavailable study', async ({ page }, info) => {
  await page.goto('/?case=S01&profile=ADVERSE&path=OLHC');
  await expect(detail(page, 'S01')).toBeVisible();
  await expect(scenario(page, 'Adverse OLHC')).toHaveAttribute('aria-pressed', 'true');
  await expect(scenario(page, 'Adverse OLHC')).toContainText('Invalidated before entry');
  await expect(scenario(page, 'Adverse OLHC')).toContainText('N/A');
  await expectChart(page);
  await page.getByRole('button', { name: 'Select decision F1' }).click();
  await expect(detail(page, 'F1')).toBeVisible();
  await expect(scenario(page, 'Adverse OLHC')).toContainText('Blocked by earlier OPEN setup');
  await expect(scenario(page, 'Adverse OLHC')).toContainText('Not applicable');
  await expectChart(page);
  await page.reload();
  await expect(detail(page, 'F1')).toBeVisible();
  await expect(scenario(page, 'Adverse OLHC')).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByLabel('Selected backtest study')).toBeEnabled();
  await page.getByLabel('Selected backtest study').selectOption('local-research');
  await expect(page).toHaveURL(/study=local-research/);
  await expect(page.getByText('Authentic research is not connected')).toBeVisible();
  await expect(rows(page)).toHaveCount(0);
  await expect(chart(page)).toHaveCount(0);
  await page.screenshot({ path: info.outputPath('unavailable-study.png'), fullPage: true });
  await expect(page.getByLabel('Selected backtest study')).toHaveValue('local-research');
  await page.reload();
  await expect(page.getByText('Authentic research is not connected')).toBeVisible();
  await expect(page.getByLabel('Selected backtest study')).toBeEnabled();
  await page.getByLabel('Selected backtest study').selectOption('btc-momentum-v0');
  await expect(page).toHaveURL(/study=btc-momentum-v0/);
  await expect(rows(page)).toHaveCount(24);
  await expectChart(page);
  await page.goto('/?study=unknown&decision=unknown&scenario=unknown');
  await expect(rows(page)).toHaveCount(24);
  await expect(scenario(page, 'Reference OHLC')).toHaveAttribute('aria-pressed', 'true');
  await expectChart(page);
});

test('mobile viewport keeps browser and chart usable', async ({ page }, info) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await expect(rows(page)).toHaveCount(24);
  await expectChart(page);
  await page.getByRole('button', { name: 'Collapse navigation' }).click();
  await expect(page.getByRole('button', { name: 'Expand navigation' })).toBeVisible();
  await page.getByRole('button', { name: 'Expand navigation' }).click();
  await page.getByLabel('Search decisions').fill('S01');
  await expect(detail(page, 'S01')).toBeVisible();
  await scenario(page, 'Reference OLHC').click();
  await expect(scenario(page, 'Reference OLHC')).toContainText('Invalidated before entry');
  await expectChart(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
  await page.screenshot({ path: info.outputPath('mobile-decision.png'), fullPage: true });
});

test('canonical decision URL and explicit fixture provenance', async ({ page }) => {
  await page.goto('/?decision=unknown');
  await expect(detail(page, 'D-024')).toBeVisible();
  await expect(page).toHaveURL(/decision=D-024/);
  await expect(page.getByLabel('Fixture provenance')).toContainText('3 original templates');
  await expect(detail(page, 'D-024')).toContainText('Fictional template F1');
  await page.goto('/?decision=S02&q=S01');
  await expect(detail(page, 'S01')).toBeVisible();
  await expect(page).toHaveURL(/decision=S01/);
  await page.reload();
  await expect(detail(page, 'S01')).toBeVisible();
  await page.getByLabel('Search decisions').fill('no-such-decision');
  await expect(rows(page)).toHaveCount(0);
  await expect.poll(() => new URL(page.url()).searchParams.has('decision')).toBe(false);
  await page.getByRole('button', { name: 'Clear filters' }).click();
  await expect(rows(page)).toHaveCount(24);
  await page.getByLabel('Search decisions').fill('S02');
  await expect(detail(page, 'S02')).toBeVisible();
  await page.getByLabel('Filter outcome').selectOption('TARGET');
  await scenario(page, 'Reference OLHC').click();
  await expect(rows(page)).toHaveCount(1);
  await expect(page.getByText('Inventory scenario: Reference OHLC. Independent of chart inspection.')).toBeVisible();
  await expect(scenario(page, 'Reference OLHC')).toHaveAttribute('aria-pressed', 'true');
  await page.reload();
  await expect(detail(page, 'S02')).toBeVisible();
  await expect(scenario(page, 'Reference OLHC')).toHaveAttribute('aria-pressed', 'true');
  await expectChart(page);
  const search = page.getByLabel('Search decisions');
  await search.fill('S');
  await search.fill('S01');
  await search.fill('S02');
  await expect(detail(page, 'S02')).toBeVisible();
  await expect.poll(() => new URL(page.url()).searchParams.get('q')).toBe('S02');
  await expect.poll(() => new URL(page.url()).searchParams.get('decision')).toBe('S02');
});

test('study overview and catalogue preserve selection and availability', async ({ page }, info) => {
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Main navigation' });
  await nav.getByRole('link', { name: 'Overview' }).click();
  await expect(page.getByRole('main', { name: 'Study overview' })).toBeVisible();
  const provenance = page.getByLabel('Fixture provenance');
  for (const [label, count] of [['Fixture records', '24'], ['Original templates', '3'], ['Scenarios', '4']]) {
    const item = provenance.getByText(label, { exact: true });
    await expect(item).toHaveCount(1);
    await expect(item.locator('..').locator('div').last()).toHaveText(count);
  }
  await expect(provenance).toContainText('Repeated templates');
  const metrics = page.getByLabel('Research metric availability');
  await expect(metrics.locator('dd')).toHaveCount(4);
  for (const label of ['Aggregate modeled R', 'Win rate', 'Profit factor', 'Drawdown']) {
    const row = metrics.locator('dl > div').filter({ has: page.getByText(label, { exact: true }) });
    await expect(row).toHaveCount(1);
    await expect(row.locator('dd')).toHaveText(/^unavailable\s*—\s*Not computed · fictional fixtures$/);
  }
  await page.screenshot({ path: info.outputPath('overview-desktop.png'), fullPage: true });
  await page.getByLabel('Selected backtest study').selectOption('local-research');
  await expect(page).toHaveURL(/overview\?study=local-research/);
  await expect(page.getByText('Authentic research is not connected')).toBeVisible();
  await expect(provenance).toHaveCount(0);
  await expect(page.getByLabel('Research metric availability')).toHaveCount(0);
  await page.reload();
  await expect(page.getByLabel('Selected backtest study')).toHaveValue('local-research');
  await nav.getByRole('link', { name: 'Backtest Studies' }).click();
  await expect(page).toHaveURL(/studies\?study=local-research/);
  const local = page.getByRole('article', { name: 'Local research · not connected' });
  for (const label of ['Decision records', 'Date range']) {
    const row = local.locator('dl > div').filter({ has: page.getByText(label, { exact: true }) });
    await expect(row).toHaveCount(1);
    await expect(row.locator('dd')).toHaveText('Unavailable');
  }
  await expect(local.getByText('Not connected', { exact: true })).toBeVisible();
  await expect(local).toContainText('Active study');
  await expect(local.getByRole('link', { name: /Inspect decisions/ })).toHaveCount(0);
  await page.screenshot({ path: info.outputPath('studies-desktop.png'), fullPage: true });
  await page.getByLabel('Selected backtest study').selectOption('btc-momentum-v0');
  await expect(page).toHaveURL(/studies\?study=btc-momentum-v0/);
  await page.reload();
  await expect(page.getByLabel('Selected backtest study')).toHaveValue('btc-momentum-v0');
  await page.getByRole('link', { name: 'Inspect decisions for BTC Momentum v0' }).click();
  await expect(rows(page)).toHaveCount(24);
  await expectChart(page);
  await page.goto('/overview?study=local-research');
  await expect(page.getByText('Authentic research is not connected')).toBeVisible();
  await page.goto('/studies?study=unknown');
  await expect(page.getByLabel('Selected backtest study')).toHaveValue('btc-momentum-v0');
  await page.setViewportSize({ width: 390, height: 844 });
  await nav.getByRole('link', { name: 'Overview' }).click();
  await expect(provenance).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
  await page.screenshot({ path: info.outputPath('overview-mobile.png'), fullPage: true });
});

test('scenario analysis, drilldown and provider diagnostics', async ({ page }, info) => {
  await page.goto('/scenario-analysis');
  const analysis = page.getByRole('main', { name: 'Scenario analysis' });
  await expect(analysis).toBeVisible();
  const provenance = page.getByLabel('Scenario fixture provenance');
  for (const [label, value] of [['Fixture records','24'],['Original templates','3'],['Registered scenarios','4']]) {
    const row = provenance.locator('dl > div').filter({ has: page.getByText(label, { exact: true }) });
    await expect(row).toHaveCount(1);
    await expect(row.locator('dd')).toHaveText(value);
  }
  const inventory = page.getByLabel('Scenario inventories');
  for (const [name, counts] of [
    ['Reference OHLC', ['24','24','16','8','8','8','0']],
    ['Reference OLHC', ['24','24','8','0','8','16','0']],
    ['Adverse OHLC', ['24','16','16','8','8','0','8']],
    ['Adverse OLHC', ['24','16','8','0','8','8','8']],
  ]) {
    const card = inventory.getByRole('article', { name });
    const labels = ['Decision records','Created setups','Completed modeled positions','Target outcomes','Stop outcomes','Expired lifecycle states','Blocked outcomes'];
    for (const [i, label] of labels.entries()) {
      const row = card.locator('dl > div').filter({ has: page.getByText(label, { exact: true }) });
      await expect(row).toHaveCount(1);
      await expect(row.locator('dd')).toHaveText(counts[i]);
    }
    for (const label of ['Aggregate modeled R','Win rate','Profit factor','Drawdown']) {
      const row = card.locator('dl > div').filter({ has: page.getByText(label, { exact: true }) });
      await expect(row).toHaveCount(1);
      await expect(row.locator('dd')).toHaveText(/^unavailable\s*—\s*Not computed · fictional fixtures$/);
    }
  }
  const disagreement = page.getByLabel('Outcome-reason disagreement');
  await expect(disagreement.locator(':scope > dl dd')).toHaveText(['24','3']);
  await expect(disagreement.getByRole('article')).toHaveCount(24);
  for (const [id, reasons] of [['S02',['TARGET','STOP','TARGET','STOP']],['S01',['STOP','INVALIDATED','STOP','INVALIDATED']],['F1',['EXPIRED','EXPIRED','BLOCKED','BLOCKED']]]) {
    await expect(disagreement.getByRole('article', {name: 'Disagreement '+id}).locator('dd')).toHaveText(reasons);
  }
  await page.screenshot({ path: info.outputPath('scenario-analysis-desktop.png'), fullPage: true });
  await disagreement.getByRole('link', {name: 'Inspect decision S02'}).click();
  await expect(detail(page, 'S02')).toBeVisible();
  await expect(scenario(page, 'Reference OHLC')).toContainText('Target hit');
  await scenario(page, 'Reference OLHC').click();
  await expect(scenario(page, 'Reference OLHC')).toContainText('Stopped out');
  await scenario(page, 'Adverse OHLC').click();
  await expect(scenario(page, 'Adverse OHLC')).toContainText('Unavailable');
  await page.getByRole('link', {name: 'Data & Diagnostics', exact: true}).click();
  const diagnostics = page.getByLabel('Provider diagnostics');
  await expect(diagnostics).toBeVisible();
  for (const [label, expected] of [
    ['Provider mode', /^Deterministic local fixtures$/],
    ['Authentic research connection', /^unavailable\s*—\s*Authentic WSL data is not connected$/],
    ['Production data interface', /^unavailable\s*—\s*Multi-decision interfaces not implemented$/],
    ['Out-of-sample data', /^withheld\s*—\s*Reserved out-of-sample data excluded$/],
    ['Indicator series', /^missing\s*—\s*Indicator series not supplied in fixtures$/],
    ['Provider-wide fixture inspection coverage', /^24 records$/],
  ]) {
    const row = diagnostics.locator('dl > div').filter({ has: page.getByText(label, { exact: true }) });
    await expect(row).toHaveCount(1);
    await expect(row.locator('dd')).toHaveText(expected);
  }
  await page.screenshot({path: info.outputPath('diagnostics-desktop.png'), fullPage: true});
  await page.getByLabel('Selected backtest study').selectOption('local-research');
  await expect(page.getByLabel('Selected study readiness')).toContainText('Authentic research is not connected');
  await expect(diagnostics.locator('dd').last()).toHaveText('24 records');
  await page.getByRole('link', {name: 'Scenario Analysis', exact: true}).click();
  await expect(page).toHaveURL(/scenario-analysis\?study=local-research/);
  await expect(page.getByText('Authentic research is not connected')).toBeVisible();
  await expect(page.getByLabel('Scenario inventories')).toHaveCount(0);
  await expect(page.getByLabel('Outcome-reason disagreement')).toHaveCount(0);
  await page.reload();
  await expect(page.getByLabel('Selected backtest study')).toHaveValue('local-research');
  await page.getByLabel('Selected backtest study').selectOption('btc-momentum-v0');
  await expect(page.getByLabel('Scenario inventories')).toBeVisible();
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
  await page.screenshot({path: info.outputPath('scenario-analysis-mobile.png'), fullPage: true});
  await page.getByRole('link', {name: 'Data & Diagnostics', exact: true}).click();
  await expect(diagnostics).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
  await page.screenshot({path: info.outputPath('diagnostics-mobile.png'), fullPage: true});
});

test('a URL cannot activate authentic research on a fixture worker', async ({ page }) => {
  const response = await page.request.get('/?mode=connected-authentic', { maxRedirects: 0 });
  expect(response.status()).toBe(403);
  expect(await response.text()).toBe('TRANSPORT_DENIED');
});
