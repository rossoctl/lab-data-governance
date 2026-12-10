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
  await page.getByRole('link', { name: 'cortex', exact: true }).click();
  await page.getByRole('link', { name: 'Sessions', exact: true }).click();
  await page.getByRole('link', { name: instance, exact: true }).click();
  const session = page.url();
  await page.getByRole('link', { name: 'Threads', exact: true }).click();
  await page.getByRole('link', { name: 'browser-thread', exact: true }).click();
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
  await expect(page.getByRole('link', { name: 'browser-exchange', exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Traces', exact: true }).click();
  await expect(page).toHaveURL(/\/ui\/traces$/);
});
