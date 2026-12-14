import { expect, test, type Page } from '@playwright/test';

const sources = '/api/sources';
const bookshop = sources + '/cortex';
const support = sources + '/support-staging';
const bookshopSessions = bookshop + '/sessions';
const sessionId = '7'.repeat(32);
const sessionPath = bookshopSessions + '/' + sessionId;
const secondSourcePage = sources + '?cursor=next-source';
const observed = {
  first_observed_at: '2026-11-12T09:30:00Z',
  last_observed_at: '2026-11-13T14:30:00Z',
};
const sourceRow = (id: string, display_name: string, sessions: number, exchanges: number) => ({
  id,
  reported_id: id,
  display_name,
  source_type: 'cortex',
  counts: { sessions, exchanges },
  ...observed,
  links: { self: sources + '/' + id },
});
const bookshopRow = sourceRow('cortex', 'Bookshop pilot', 1, 6);
const supportRow = sourceRow('support-staging', 'Support staging', 0, 2);
const sessionRow = {
  id: sessionId, reported_id: 'bookshop-reported-session', counts: { threads: 2, exchanges: 6 },
  ...observed, links: { self: sessionPath },
};

async function mockCatalogues(page: Page, firstPage = [bookshopRow, supportRow]) {
  await page.route('**/api/sources**', async route => {
    const url = new URL(route.request().url());
    const pathname = url.pathname;
    if (pathname === sources) {
      if (url.searchParams.get('cursor') === 'next-source') {
        return route.fulfill({ json: { items: [supportRow], links: {} } });
      }
      return route.fulfill({
        json: { items: firstPage, links: firstPage.length === 1 ? { next: secondSourcePage } : {} },
      });
    }
    if (pathname === bookshop || pathname === support) {
      return route.fulfill({ json: {
        data: pathname === bookshop ? bookshopRow : supportRow,
        links: { self: pathname, sessions: pathname + '/sessions' },
      } });
    }
    if (pathname === bookshopSessions || pathname === support + '/sessions') {
      return route.fulfill({ json: { items: pathname === bookshopSessions ? [sessionRow] : [], links: {} } });
    }
    if (pathname === sessionPath) {
      return route.fulfill({ json: { data: sessionRow, links: { self: sessionPath, source: bookshop } } });
    }
    if (pathname.endsWith('/events')) return route.fulfill({ status: 200, contentType: 'text/event-stream', body: '' });
    return route.fulfill({ status: 404, json: { error: { message: 'Unknown source fixture' } } });
  });
}

test('source rows select in place and preserve the right panel across reload and Back', async ({ page }) => {
  await mockCatalogues(page);
  let finishDetailRead!: () => void;
  const detailRead = new Promise<void>(resolve => { finishDetailRead = resolve; });
  await page.route('**/api/sources/cortex', async route => {
    await detailRead;
    await route.fallback();
  });
  await page.goto('/ui/sources');
  const catalogue = page.getByRole('grid', { name: 'Sources', exact: true });
  const bookshopRow = catalogue.getByRole('row', { name: /Bookshop pilot/ });
  const supportRow = catalogue.getByRole('row', { name: /Support staging/ });
  const details = page.getByRole('complementary', { name: 'Source details' });

  await expect(catalogue.getByRole('columnheader')).toHaveText(['Source', 'Type', 'Sessions', 'Last observed']);
  await expect(bookshopRow.getByRole('gridcell')).toHaveText(['Bookshop pilot', /cortex/i, '1 session', /2026/]);
  await expect(supportRow.getByRole('gridcell')).toHaveText(['Support staging', /cortex/i, '0 sessions', /2026/]);

  try {
    await bookshopRow.getByRole('gridcell', { name: '1 session', exact: true }).click();
    await expect(page).toHaveURL('/ui/sources?selected=cortex');
    await expect(bookshopRow).toHaveAttribute('aria-selected', 'true');
    await expect(details.getByRole('status', { name: 'Loading source details' })).toBeVisible();
  } finally {
    finishDetailRead();
  }
  await expect(details.getByRole('heading', { name: 'Bookshop pilot', exact: true })).toBeVisible();
  await expect(details.getByRole('link', { name: 'Open source' })).toHaveAttribute('href', '/ui/sources/cortex/sessions');
  await expect(details.getByRole('term').filter({ hasText: /^Source ID$/ }).locator('xpath=following-sibling::dd[1]')).toHaveText('cortex');
  await expect(details.locator('time')).toHaveCount(2);
  const listBox = (await catalogue.boundingBox())!;
  const panelBox = (await details.boundingBox())!;
  expect(panelBox.x).toBeGreaterThanOrEqual(listBox.x + listBox.width - 1);
  expect(panelBox.y).toBeLessThan(listBox.y + listBox.height);

  await supportRow.getByRole('gridcell', { name: /2026/ }).click();
  await expect(page).toHaveURL('/ui/sources?selected=support-staging');
  await expect(supportRow).toHaveAttribute('aria-selected', 'true');
  await expect(details.getByRole('heading', { name: 'Support staging', exact: true })).toBeVisible();
  await page.reload();
  await expect(supportRow).toHaveAttribute('aria-selected', 'true');
  await expect(details.getByRole('heading', { name: 'Support staging', exact: true })).toBeVisible();
  await page.goBack();
  await expect(page).toHaveURL('/ui/sources?selected=cortex');
  await expect(bookshopRow).toHaveAttribute('aria-selected', 'true');
  await expect(details.getByRole('heading', { name: 'Bookshop pilot', exact: true })).toBeVisible();

  await details.getByRole('button', { name: 'Close details' }).click();
  await expect(page).toHaveURL('/ui/sources');
  await expect(details).toHaveCount(0);
  await expect(bookshopRow.getByRole('button', { name: 'Bookshop pilot' })).toBeFocused();
});

test('keyboard selection preserves the catalogue page and closing returns focus', async ({ page }) => {
  await mockCatalogues(page, [bookshopRow]);
  await page.goto('/ui/sources');
  await page.getByRole('button', { name: 'Next page', exact: true }).click();
  const url = new URL(page.url());
  expect(url.searchParams.get('catalogue_page')).toBe(secondSourcePage);
  const catalogue = page.getByRole('grid', { name: 'Sources', exact: true });
  const row = catalogue.getByRole('button', { name: 'Support staging', exact: true });
  const details = page.getByRole('complementary', { name: 'Source details' });
  await expect(catalogue.getByRole('button', { name: 'Bookshop pilot' })).toHaveCount(0);
  await row.focus();
  await page.keyboard.press('Enter');
  url.searchParams.set('selected', 'support-staging');
  await expect(page).toHaveURL(url.href);
  await expect(row).toHaveAttribute('aria-expanded', 'true');
  await expect(details).toBeFocused();

  await page.reload();
  await expect(row).toHaveAttribute('aria-expanded', 'true');
  await expect(details.getByRole('link', { name: 'Open source' })).toBeVisible();
  await details.getByRole('button', { name: 'Close details' }).focus();
  await page.keyboard.press('Escape');
  url.searchParams.delete('selected');
  await expect(page).toHaveURL(url.href);
  await expect(details).toHaveCount(0);
  await expect(row).toBeFocused();
});

test('double-clicks outside the name open canonical Source and Session pages', async ({ page }) => {
  await mockCatalogues(page);
  await page.goto('/ui/sources');
  const catalogue = page.getByRole('grid', { name: 'Sources', exact: true });
  const bookshopRow = catalogue.getByRole('row', { name: /Bookshop pilot/ });
  await bookshopRow.getByRole('gridcell', { name: '1 session', exact: true }).dblclick();
  await expect(page).toHaveURL('/ui/sources/cortex/sessions');
  const sessions = page.getByRole('grid', { name: 'Sessions', exact: true });
  await expect(sessions.getByText(sessionRow.reported_id, { exact: true })).toBeVisible();
  await expect(page.getByRole('grid', { name: 'Session interactions' })).toHaveCount(0);

  await page.goto('/ui/sources/cortex/sessions');
  const sessionRowMatch = sessions.getByRole('row', { name: /bookshop-reported-session/ });
  await sessionRowMatch.getByRole('gridcell', { name: /2026/ }).click();
  await expect(page).toHaveURL(`/ui/sources/cortex/sessions?selected=${sessionId}`);
  const details = page.getByRole('complementary', { name: 'Session details' });
  await expect(details.getByRole('term').filter({ hasText: /^Reported session ID$/ }).locator('xpath=following-sibling::dd[1]'))
    .toHaveText(sessionRow.reported_id);
  await expect(sessionRowMatch).toHaveAttribute('aria-selected', 'true');
  await expect(details.getByText('2 threads', { exact: true })).toBeVisible();
  await expect(details.getByText('6 exchanges', { exact: true })).toBeVisible();
  await expect(details.getByRole('link', { name: 'Open session' })).toBeVisible();
  await page.reload();
  await expect(sessionRowMatch).toHaveAttribute('aria-selected', 'true');
  await expect(details.getByRole('term').filter({ hasText: /^Reported session ID$/ }).locator('xpath=following-sibling::dd[1]'))
    .toHaveText(sessionRow.reported_id);
  await details.getByRole('button', { name: 'Close details' }).click();
  await sessionRowMatch.getByRole('gridcell', { name: /2026/ }).dblclick();
  await expect(page).toHaveURL(`/ui/sources/cortex/sessions/${sessionId}/threads`);
  await expect(page.getByRole('heading', { name: `Session ${sessionRow.reported_id}` })).toBeVisible();
});

test('empty Sources and an observed Source with no sessions show the relevant empty state', async ({ page }) => {
  await mockCatalogues(page, []);
  await page.goto('/ui/sources');
  await expect(page.getByText('No sources observed.')).toBeVisible();
  await expect(page.getByRole('complementary', { name: 'Source details' })).toHaveCount(0);
  await page.goto('/ui/sources/support-staging');
  await expect(page.getByRole('heading', { name: 'Support staging', exact: true })).toBeVisible();
  await expect(page.getByText('No sessions observed.')).toBeVisible();
  await expect(page.getByRole('complementary', { name: 'Session details' })).toHaveCount(0);
});

test.describe('touch catalogue', () => {
  test.use({ viewport: { width: 390, height: 720 }, isMobile: true, hasTouch: true });

  test('touch opens both details panels and their actions fit the narrow viewport', async ({ page }) => {
    await mockCatalogues(page);
    await page.goto('/ui/sources');
    const sources = page.getByRole('grid', { name: 'Sources', exact: true });
    const sourceDetails = page.getByRole('complementary', { name: 'Source details' });
    await sources.getByRole('gridcell', { name: /1 session$/ }).tap();
    await expect(page).toHaveURL('/ui/sources?selected=cortex');
    const openSource = sourceDetails.getByRole('link', { name: 'Open source' });
    await expect(openSource).toBeVisible();
    const sourceBox = (await sources.boundingBox())!;
    const panelBox = (await sourceDetails.boundingBox())!;
    expect(panelBox.y).toBeGreaterThanOrEqual(sourceBox.y + sourceBox.height - 1);
    expect(panelBox.x).toBeGreaterThanOrEqual(0);
    expect(panelBox.x + panelBox.width).toBeLessThanOrEqual(391);

    await openSource.tap();
    await expect(page).toHaveURL('/ui/sources/cortex/sessions');
    const sessions = page.getByRole('grid', { name: 'Sessions', exact: true });
    await sessions.getByRole('row', { name: /bookshop-reported-session/ })
      .getByRole('gridcell', { name: /2026/ }).tap();
    await expect(page).toHaveURL(`/ui/sources/cortex/sessions?selected=${sessionId}`);
    const sessionDetails = page.getByRole('complementary', { name: 'Session details' });
    const openSession = sessionDetails.getByRole('link', { name: 'Open session' });
    await expect(openSession).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(391);
    await openSession.tap();
    await expect(page).toHaveURL(`/ui/sources/cortex/sessions/${sessionId}/threads`);
    await page.goBack();
    await expect(page).toHaveURL(`/ui/sources/cortex/sessions?selected=${sessionId}`);
    await expect(openSession).toBeVisible();
  });
});
