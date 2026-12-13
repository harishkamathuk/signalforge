import { test, expect } from '@playwright/test';

test.use({ viewport: { width: 949, height: 914 }, deviceScaleFactor: 1 });

async function measure(page) {
  return page.getByRole('complementary', { name: 'Decision browser' }).evaluate((list) => {
    const previous = list.querySelector('[aria-label="Previous decision"]');
    const next = list.querySelector('[aria-label="Next decision"]');
    const position = previous?.parentElement?.querySelector('span');
    const rows = list.querySelector('.decision-rows');
    const rect = (element) => {
      if (!element) throw new Error('Missing navigation element');
      const { x, y, width, height, right, bottom } = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      let contained = list.contains(element) && width > 0 && height > 0 && x >= 0 && y >= 0 &&
        right <= innerWidth && bottom <= innerHeight &&
        style.visibility === 'visible' && style.display !== 'none';
      for (let ancestor = element.parentElement; ancestor; ancestor = ancestor.parentElement) {
        const bounds = ancestor.getBoundingClientRect();
        const css = getComputedStyle(ancestor);
        if (/hidden|clip|auto|scroll/.test(css.overflowY)) contained &&= y >= bounds.top && bottom <= bounds.bottom;
        if (/hidden|clip|auto|scroll/.test(css.overflowX)) contained &&= x >= bounds.left && right <= bounds.right;
      }
      const hit = document.elementFromPoint(x + width / 2, y + height / 2);
      const disabled = element.matches('button:disabled');
      const reachable = !!hit && element.contains(hit);
      // Disabled shared Buttons deliberately use pointer-events:none. Check
      // that their own navigation strip is hit, not an unrelated overlay.
      const unobscured = reachable || (disabled && style.pointerEvents === 'none' &&
        hit === element.parentElement);
      return { x, y, width, height, right, bottom, contained, reachable, disabled,
        pointerEvents: style.pointerEvents, unobscured };
    };
    return {
      viewport: { width: innerWidth, height: innerHeight, dpr: devicePixelRatio },
      scroll: { x: scrollX, y: scrollY },
      layout: getComputedStyle(list.parentElement).gridTemplateColumns,
      horizontalOverflow: document.documentElement.scrollWidth > innerWidth + 1,
      rows: { height: rows.clientHeight, scrollHeight: rows.scrollHeight, scrollTop: rows.scrollTop },
      previous: rect(previous), next: rect(next), position: rect(position),
    };
  });
}

test('UX03-F01 navigation is reachable before outer scrolling at owner viewport', async ({ page }, info) => {
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const response = await page.goto('/');
  expect(response?.ok()).toBe(true);
  await expect(page.getByRole('button', { name: /^Select decision / })).toHaveCount(24);
  await expect(page.getByLabel('Selected backtest study')).toBeEnabled();
  await page.evaluate(() => document.fonts.ready);
  const evidence = await measure(page);
  console.log('UX03-F01 viewport evidence:', JSON.stringify(evidence));
  await info.attach('viewport-measurements', { body: JSON.stringify(evidence, null, 2), contentType: 'application/json' });
  await page.screenshot({ path: info.outputPath('owner-viewport.png'), fullPage: false });
  expect(evidence.viewport).toEqual({ width: 949, height: 914, dpr: 1 });
  expect(evidence.scroll).toEqual({ x: 0, y: 0 });
  expect(evidence.previous.contained && evidence.previous.reachable, 'Previous decision within initial viewport').toBe(true);
  expect(evidence.next.contained && evidence.next.reachable, 'Next decision within initial viewport').toBe(true);
  expect(evidence.position.contained && evidence.position.reachable, 'Decision position within initial viewport').toBe(true);
  expect(errors).toEqual([]);
});

const previous = page => page.getByRole('button', { name: 'Previous decision' });
const next = page => page.getByRole('button', { name: 'Next decision' });
const rows = page => page.getByRole('button', { name: /^Select decision / });
const position = page => previous(page).locator('..').locator('span');
async function assertNavigation(page, info, label) {
  const data = await measure(page);
  console.log('UX03-F01 '+label+': '+JSON.stringify(data));
  await info.attach(label, { body: JSON.stringify(data), contentType: 'application/json' });
  for (const [name, control] of [['previous', data.previous], ['next', data.next]]) {
    expect(control.contained && control.unobscured, label+' '+name+' visible').toBe(true);
    expect(control.reachable, label+' '+name+' pointer reachability').toBe(!control.disabled);
    if (control.disabled) expect(control.pointerEvents).toBe('none');
  }
  expect(data.position.contained && data.position.reachable, label+' position').toBe(true);
  expect(data.horizontalOverflow).toBe(false);
  return data;
}
for (const [width,height] of [[949,914],[1023,914],[1024,914],[1280,720],[1440,900]]) {
  test('desktop navigation remains accessible '+width+'x'+height, async ({page},info) => {
    await page.setViewportSize({width,height});
    await page.goto('/');
    await expect(rows(page)).toHaveCount(24);
    await expect(page.getByLabel('Selected backtest study')).toBeEnabled();
    await page.evaluate(() => document.fonts.ready);
    const initial = await assertNavigation(page,info,'expanded');
    expect(initial.scroll.y).toBe(0);
    expect(initial.rows.scrollHeight).toBeGreaterThan(initial.rows.height);
    await page.screenshot({path:info.outputPath('expanded.png')});
    await page.locator('.decision-rows').evaluate(el => { el.scrollTop = el.scrollHeight; });
    const scrolled = await assertNavigation(page,info,'rows-scrolled');
    expect(scrolled.rows.scrollTop).toBeGreaterThan(0);
    expect(scrolled.scroll.y).toBe(0);
    await page.getByRole('button',{name:'Collapse navigation'}).click();
    await page.evaluate(() => window.scrollTo(0,0));
    await expect(page.getByRole('button',{name:'Expand navigation'})).toBeVisible();
    await assertNavigation(page,info,'collapsed');
    await page.screenshot({path:info.outputPath('collapsed.png')});
  });
}

test('navigation follows visible inventory, including boundary and empty states', async ({page},info) => {
  await page.goto('/');
  await expect(rows(page)).toHaveCount(24);
  await expect(page.getByLabel('Selected backtest study')).toBeEnabled();
  await page.getByLabel('Sort decisions').selectOption('oldest');
  await rows(page).first().click();
  await expect(position(page)).toHaveText('1 / 24');
  await expect(previous(page)).toBeDisabled();
  await next(page).click();
  await expect(position(page)).toHaveText('2 / 24');
  const selected = await rows(page).nth(1).getAttribute('aria-label');
  await expect(rows(page).nth(1)).toHaveAttribute('aria-pressed','true');
  await expect(page.getByRole('article',{name:selected.replace('Select decision ','Decision ')+' detail'})).toBeVisible();
  await previous(page).click();
  await expect(position(page)).toHaveText('1 / 24');
  await rows(page).last().click();
  await expect(position(page)).toHaveText('24 / 24');
  await expect(next(page)).toBeDisabled();
  await previous(page).click();
  await expect(position(page)).toHaveText('23 / 24');
  await page.getByLabel('Filter outcome').selectOption('TARGET');
  await expect(rows(page)).toHaveCount(8);
  await page.evaluate(() => window.scrollTo(0,0));
  const filtered = await assertNavigation(page,info,'active-filter');
  expect(filtered.previous.disabled).toBe(true);
  expect(filtered.next.disabled).toBe(false);
  await expect(position(page)).toHaveText('1 / 8');
  await next(page).click();
  await expect(position(page)).toHaveText('2 / 8');
  await previous(page).click();
  await expect(position(page)).toHaveText('1 / 8');
  await page.getByRole('button',{name:'Clear filters'}).click();
  await page.getByLabel('Search decisions').fill('S01');
  await expect(position(page)).toHaveText('1 / 1');
  await page.evaluate(() => window.scrollTo(0,0));
  await assertNavigation(page,info,'single');
  await expect(previous(page)).toBeDisabled();
  await expect(next(page)).toBeDisabled();
  await page.getByLabel('Search decisions').fill('no-such-decision');
  await expect(position(page)).toHaveText('0 / 0');
  await page.evaluate(() => window.scrollTo(0,0));
  await assertNavigation(page,info,'empty');
  await expect(previous(page)).toBeDisabled();
  await expect(next(page)).toBeDisabled();
  await expect(page.getByTestId('price-chart')).toHaveCount(0);
  await page.getByRole('button',{name:'Clear filters'}).click();
  await expect(rows(page)).toHaveCount(24);
});
