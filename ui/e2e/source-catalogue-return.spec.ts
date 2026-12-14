import { randomUUID } from 'node:crypto';
import { expect, test, type APIRequestContext } from '@playwright/test';

test.describe.configure({ mode: 'default' });

test.skip(process.env.DG_CAPTURE_E2E !== '1' || process.env.DG_NAMED_SOURCES_E2E !== '1',
  'Requires a local DG API and capture worker configured with Bookshop pilot and Support staging.');

async function capture(request: APIRequestContext, source: string, instance: string, session: string, exchange: string) {
  const result = await request.post(`/api/v1/sources/${source}/instances/${instance}/reviews`, { data: {
    id: exchange, exchange_id: exchange, phase: 'request', state: 'pending', method: 'POST',
    url: 'https://provider.invalid/v1/responses',
    headers: { 'User-Agent': ['codex/1.0'], 'X-Codex-Session-Id': [session], 'Thread-Id': ['shared-thread'] },
    body_base64: Buffer.from(JSON.stringify({ model: 'catalogue-model', input: 'Source catalogue fixture' })).toString('base64'),
  } });
  expect(result.status()).toBe(201);
}

type Session = { id: string; reported_id: string; links: { self: string; interactions: string } };

async function waitForSession(request: APIRequestContext, source: string, fixture: string, exchangeCount: number) {
  let session: Session | undefined;
  await expect.poll(async () => {
    const reply = await request.get(`/api/sources/${source}/sessions`);
    if (!reply.ok()) return 0;
    const { items } = await reply.json();
    session = items.find((item: Session) => item.reported_id === fixture);
    if (!session) return 0;
    const interactions = await request.get(session.links.interactions);
    return interactions.ok() ? (await interactions.json()).items.length : 0;
  }).toBe(exchangeCount);
  return session!;
}

test('Back to sources restores the later page, selected source, and keyboard focus', async ({ page, request }) => {
  const fixture = randomUUID();
  await capture(request, 'cortex', fixture, fixture, 'opening');
  await capture(request, 'support-staging', fixture, fixture, 'opening');
  await waitForSession(request, 'cortex', fixture, 1);
  await waitForSession(request, 'support-staging', fixture, 1);

  const first = await (await request.get('/api/sources?limit=1')).json();
  const later = await (await request.get(first.links.next)).json();
  expect(later.items).toHaveLength(1);
  const source = later.items[0];
  const sourceName = source.id === 'cortex' ? 'Bookshop pilot' : 'Support staging';
  const sourcePage = new URL('/ui/sources', 'http://fixture.invalid');
  sourcePage.searchParams.set('catalogue_page', first.links.next);
  await page.goto(sourcePage.pathname + sourcePage.search);
  const catalogue = page.getByRole('grid', { name: 'Sources', exact: true });
  const rowButton = catalogue.getByRole('button', { name: sourceName, exact: true });
  const row = catalogue.getByRole('row').filter({ has: page.getByRole('button', { name: sourceName, exact: true }) });

  await row.getByRole('gridcell', { name: 'Cortex', exact: true }).click();
  const details = page.getByRole('complementary', { name: 'Source details' });
  await expect(details.getByRole('heading', { name: sourceName, exact: true })).toBeVisible();
  await expect(details.getByText(source.id, { exact: true })).toBeVisible();
  await expect(details.locator('time')).toHaveCount(2);
  await expect(details.getByText(/codex 1.0/i)).toBeVisible();
  sourcePage.searchParams.set('selected', source.id);
  await expect(page).toHaveURL(sourcePage.pathname + sourcePage.search);
  await page.reload();
  await expect(row).toHaveAttribute('aria-selected', 'true');
  await expect(details.getByRole('heading', { name: sourceName, exact: true })).toBeVisible();
  const destination = `/ui/sources/${source.id}`;
  await row.getByRole('gridcell', { name: 'Cortex', exact: true }).dblclick();
  await expect(page).toHaveURL(destination);
  await expect(page.getByRole('grid', { name: 'Sessions', exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Entities', exact: true }).click();
  await page.reload();
  await expect(page.getByRole('link', { name: 'Entities', exact: true })).toHaveAttribute('aria-current', 'page');
  await expect(page.getByRole('heading', { name: sourceName, exact: true })).toBeVisible();

  await page.getByRole('link', { name: 'Back to sources', exact: true }).click();
  await expect(page).toHaveURL(sourcePage.pathname + sourcePage.search);
  await expect(row).toHaveAttribute('aria-selected', 'true');
  await expect(rowButton).toBeFocused();

  const open = details.getByRole('link', { name: 'Open source', exact: true });
  await open.focus();
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(destination);
  await page.goBack();
  await expect(page).toHaveURL(sourcePage.pathname + sourcePage.search);
  await expect(row).toHaveAttribute('aria-selected', 'true');
});

test.describe('touch session navigation', () => {
  test.use({ viewport: { width: 390, height: 720 }, isMobile: true, hasTouch: true });

  test('Back to sessions restores a touch-opened row and a bookmark returns to its owning source', async ({ page, request }) => {
    const fixture = randomUUID();
    const support = '/ui/sources/support-staging';
    const sessionsApi = '/api/sources/support-staging/sessions';
    await capture(request, 'cortex', fixture, fixture, 'opening');
    await capture(request, 'support-staging', fixture, fixture, 'opening');
    await capture(request, 'support-staging', fixture, fixture, 'followup');
    const bookshop = await waitForSession(request, 'cortex', fixture, 1);
    const session = await waitForSession(request, 'support-staging', fixture, 2);
    await capture(request, 'support-staging', fixture, fixture + '-recent', 'recent');
    await waitForSession(request, 'support-staging', fixture + '-recent', 1);

    const firstPage = new URLSearchParams({ catalogue_page: sessionsApi + '?limit=1' });
    await page.goto(support + '/sessions?' + firstPage);
    const sessions = page.getByRole('grid', { name: 'Sessions', exact: true });
    await expect(sessions.getByRole('button', { name: fixture + '-recent' })).toBeVisible();
    await page.getByRole('button', { name: 'Next page', exact: true }).tap();
    const rowButton = sessions.getByRole('button', { name: fixture, exact: true });
    const row = sessions.getByRole('row').filter({ has: page.getByRole('button', { name: fixture, exact: true }) });
    await row.getByRole('gridcell', { name: /2 exchanges$/ }).tap();
    await expect(page).toHaveURL(new RegExp(`selected=${session.id}$`));
    const selected = page.url();
    const details = page.getByRole('complementary', { name: 'Session details' });
    await expect(details.getByText(fixture, { exact: true })).toBeVisible();
    await expect(details.getByText('1 thread', { exact: true })).toBeVisible();
    await expect(details.locator('time')).toHaveCount(2);
    await details.getByRole('link', { name: 'Open session', exact: true }).tap();
    const bookmark = support + '/sessions/' + session.id;
    await expect(page).toHaveURL(bookmark);
    const back = page.getByRole('link', { name: 'Back to sessions', exact: true });
    await expect(back).toBeVisible();
    await expect(page.getByText('Support staging', { exact: true })).toBeVisible();
    await page.reload();
    await back.tap();
    await expect(page).toHaveURL(selected);
    await expect(row).toHaveAttribute('aria-selected', 'true');
    await expect(rowButton).toBeFocused();

    await row.getByRole('gridcell', { name: /2 exchanges$/ }).dblclick();
    await expect(page).toHaveURL(bookmark);

    const fresh = await page.context().newPage();
    const freshBack = fresh.getByRole('link', { name: 'Back to sessions', exact: true });
    await fresh.goto(bookmark);
    await expect(freshBack).toHaveAttribute('href', support);
    await freshBack.tap();
    await expect(fresh).toHaveURL(support);
    const firstPageSession = fresh.getByRole('grid', { name: 'Sessions', exact: true }).getByRole('row')
      .filter({ has: fresh.getByRole('button', { name: fixture, exact: true }) });
    await expect(firstPageSession.getByText('2 exchanges')).toBeVisible();

    await fresh.goto('/ui/sources/cortex/sessions/' + bookshop.id);
    await expect(fresh.getByText('Bookshop pilot', { exact: true })).toBeVisible();
    await expect(freshBack).toHaveAttribute('href', '/ui/sources/cortex');
  });
});
