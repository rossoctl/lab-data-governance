import { expect, test } from '@playwright/test';

test('browse a saved exchange through Sources while Traces remains available', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1', 'Requires a local DG API and running capture processor.');

  const instance = `browser-${Date.now()}`;
  const collection = `/api/v1/sources/cortex/instances/${instance}/reviews`;
  const body = {
    input: 'Browser navigation fixture',
    client_metadata: {
      'x-codex-turn-metadata': JSON.stringify({ session_id: instance, thread_id: 'browser-thread' }),
    },
  };
  const input = {
    id: 'browser-request',
    exchange_id: 'browser-exchange',
    phase: 'request',
    state: 'pending',
    method: 'POST',
    url: 'https://provider.invalid/v1/responses',
    headers: { 'User-Agent': ['codex/1.0'] },
    body_base64: Buffer.from(JSON.stringify(body)).toString('base64'),
  };
  expect((await request.post(collection, { data: input })).status()).toBe(201);
  expect((await request.post(collection, { data: {
    ...input, id: 'browser-response', phase: 'response', state: 'capturing', status_code: 200,
  } })).status()).toBe(201);

  await expect.poll(async () => {
    const response = await request.get('/api/sources/cortex/sessions');
    if (!response.ok()) return false;
    const data = await response.json();
    return data.items.some((item: { reported_id: string }) => item.reported_id === instance);
  }).toBe(true);

  await page.goto('/ui/traces');
  await page.getByRole('link', { name: 'Sources', exact: true }).click();
  const catalogue = await (await request.get('/api/sources/cortex')).json();
  await page.getByRole('grid', { name: 'Sources', exact: true })
    .getByRole('button', { name: catalogue.data.display_name ?? 'cortex', exact: true }).click();
  await page.getByRole('link', { name: 'Open source', exact: true }).click();
  await expect(page).toHaveURL('/ui/sources/cortex/sessions');
  await page.getByRole('grid', { name: 'Sessions', exact: true })
    .getByRole('button', { name: instance, exact: true }).click();
  await page.getByRole('link', { name: 'Open session', exact: true }).click();
  const session = page.url();
  await page.getByRole('button', { name: 'browser-thread', exact: true }).click();
  await page.getByRole('link', { name: 'View exchanges', exact: true }).click();
  await page.getByRole('link', { name: 'browser-exchange', exact: true }).click();
  await expect(page.getByText('Browser navigation fixture', { exact: true })).toBeVisible();
  await page.getByRole('tab', { name: 'Response' }).click();
  await expect(page.getByText('Capturing', { exact: true })).toBeVisible();
  await expect(page.getByText('Native leg unavailable', { exact: true })).toBeVisible();
  const url = page.url();
  await page.reload();
  await expect(page).toHaveURL(url);
  await expect(page.getByRole('tab', { name: 'Response', selected: true })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Download Raw' })).toBeVisible();
  const exchange = new URL(url).pathname.replace(/^\/ui\//, '/api/');
  const history = await (await request.get(exchange + '?history_limit=1')).json();
  const continued = new URL(url);
  continued.searchParams.set('history_page', history.links.history_next);
  await page.goto(continued.href);
  const observations = page.locator('details').filter({ has: page.getByText(/^Capture history/) });
  await expect(observations.getByRole('listitem')).toHaveCount(1);
  await expect(observations.getByRole('button', { name: 'First observations' })).toBeVisible();
  await page.reload();
  await expect(observations.getByRole('button', { name: 'First observations' })).toBeVisible();
  await observations.getByRole('button', { name: 'First observations' }).click();
  await expect(observations.getByRole('listitem').first()).toBeVisible();
  expect(await observations.getByRole('listitem').count()).toBeGreaterThan(1);
  await page.goto(session);
  await expect(page.getByRole('button', { name: 'browser-thread', exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Traces', exact: true }).click();
  await expect(page).toHaveURL(/\/ui\/traces$/);
});

test('configured Sources of the same type keep captured sessions and counts separate', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1' || process.env.DG_NAMED_SOURCES_E2E !== '1',
    'Requires a local API and capture processor configured with Bookshop pilot and Support staging.');

  const instance = `named-sources-${Date.now()}`;
  const bookshopOnly = `${instance}-bookshop`;
  const supportOnly = `${instance}-support`;
  const capture = async (source: string, sessionId: string, exchangeId: string) => {
    const result = await request.post(`/api/v1/sources/${source}/instances/${instance}/reviews`, { data: {
      id: exchangeId, exchange_id: exchangeId, phase: 'request', state: 'pending',
      method: 'POST', url: 'https://provider.invalid/v1/responses',
      headers: { 'User-Agent': ['codex/1.0'], 'X-Codex-Session-Id': [sessionId], 'Thread-Id': ['shared-thread'] },
      body_base64: Buffer.from(JSON.stringify({ input: 'Named source capture fixture' })).toString('base64'),
    } });
    expect(result.status()).toBe(201);
  };
  await capture('cortex', instance, 'shared-exchange');
  await capture('cortex', bookshopOnly, 'bookshop-exchange');
  await capture('support-staging', instance, 'shared-exchange');
  await capture('support-staging', instance, 'second-support-exchange');
  await capture('support-staging', supportOnly, 'support-exchange');

  type CapturedSession = { id: string; reported_id: string; counts: { threads: number; exchanges: number } };
  const sessionsFor = async (source: string): Promise<CapturedSession[]> => {
    const result = await request.get(`/api/sources/${source}/sessions`);
    expect(result.ok()).toBe(true);
    return (await result.json()).items;
  };
  await expect.poll(async () => {
    const [bookshop, support] = await Promise.all([sessionsFor('cortex'), sessionsFor('support-staging')]);
    return [
      bookshop.find(session => session.reported_id === instance)?.counts.exchanges,
      bookshop.some(session => session.reported_id === bookshopOnly),
      support.find(session => session.reported_id === instance)?.counts.exchanges,
      support.some(session => session.reported_id === supportOnly),
    ];
  }).toEqual([1, true, 2, true]);
  const [bookshop, support] = await Promise.all([sessionsFor('cortex'), sessionsFor('support-staging')]);
  const bookshopShared = bookshop.find(session => session.reported_id === instance)!;
  const supportShared = support.find(session => session.reported_id === instance)!;
  expect(bookshopShared.id).not.toBe(supportShared.id);

  const sourceResult = await request.get('/api/sources/support-staging');
  expect(sourceResult.ok()).toBe(true);
  const { data: supportSource } = await sourceResult.json();
  expect(supportSource.counts.sessions).not.toBe(supportSource.counts.exchanges);

  await page.goto('/ui/sources');
  const sources = page.getByRole('grid', { name: 'Sources', exact: true });
  const bookshopRow = sources.getByRole('row', { name: /Bookshop pilot/ });
  const supportRow = sources.getByRole('row', { name: /Support staging/ });
  const supportCount = supportRow.getByRole('gridcell', { name: `${supportSource.counts.sessions} sessions`, exact: true });
  await expect(bookshopRow.getByRole('gridcell', { name: /^cortex$/i })).toBeVisible();
  await expect(supportRow.getByRole('gridcell', { name: /^cortex$/i })).toBeVisible();
  await supportCount.dblclick();
  await expect(page).toHaveURL('/ui/sources/support-staging/sessions');

  const sessions = page.getByRole('grid', { name: 'Sessions', exact: true });
  await expect(sessions.getByRole('button', { name: supportOnly, exact: true })).toBeVisible();
  await expect(sessions.getByRole('button', { name: bookshopOnly, exact: true })).toHaveCount(0);
  const shared = sessions.getByRole('row').filter({ has: page.getByRole('button', { name: instance, exact: true }) });
  await shared.getByRole('gridcell', { name: '2 exchanges', exact: true }).click();
  await expect(page).toHaveURL(`/ui/sources/support-staging/sessions?selected=${supportShared.id}`);
  const details = page.getByRole('complementary', { name: 'Session details' });
  await expect(details.getByRole('term').filter({ hasText: /^Reported session ID$/ }).locator('xpath=following-sibling::dd[1]'))
    .toHaveText(instance);
  await details.getByRole('link', { name: 'Open session', exact: true }).click();
  await expect(page).toHaveURL(`/ui/sources/support-staging/sessions/${supportShared.id}/threads`);
  await page.getByRole('button', { name: 'shared-thread', exact: true }).click();
  await page.getByRole('link', { name: 'View exchanges', exact: true }).click();
  const exchanges = page.getByRole('grid', { name: 'Exchanges', exact: true });
  await expect(exchanges.getByRole('link', { name: 'second-support-exchange', exact: true })).toBeVisible();
  await expect(exchanges.getByRole('link', { name: 'shared-exchange', exact: true })).toBeVisible();

  await page.goto('/ui/sources/cortex');
  await expect(sessions.getByRole('button', { name: bookshopOnly, exact: true })).toBeVisible();
  await expect(sessions.getByRole('button', { name: supportOnly, exact: true })).toHaveCount(0);
});
