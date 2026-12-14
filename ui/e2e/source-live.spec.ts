import { expect, test } from '@playwright/test';

test('poll an open response while the stream is down and retain its selection on reconnect', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1', 'Requires a local DG API and running capture processor.');

  const instance = `live-${Date.now()}`;
  const source = '/api/sources/cortex';
  const producer = `/api/v1/sources/cortex/instances/${instance}/reviews`;
  let failStreams = false;
  let conditionalReads = 0;
  let byteReads = 0;
  await page.route('**/api/sources/**', route => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/events') && failStreams) return route.abort();
    if (route.request().headers()['if-none-match']) conditionalReads++;
    if (url.pathname.endsWith('/raw') || url.pathname.includes('/values/')) byteReads++;
    return route.continue();
  });

  const body = {
    input: 'Live fixture',
    client_metadata: { session_id: instance, thread_id: 'live-thread' },
  };
  const input = {
    id: 'request', exchange_id: 'live-exchange', phase: 'request', state: 'pending', method: 'POST',
    url: 'https://provider.invalid/v1/responses', headers: { 'X-Codex-Session-Id': [instance], 'Thread-Id': ['live-thread'] },
    body_base64: Buffer.from(JSON.stringify(body)).toString('base64'),
  };
  expect((await request.post(producer, { data: input })).status()).toBe(201);
  let exchange = '';
  await expect.poll(async () => {
    const diagnostics = await (await request.get(`${source}/diagnostics`)).json();
    exchange = diagnostics.items.find((item: { producer_instance_id: string }) =>
      item.producer_instance_id === instance)?.links?.exchange ?? '';
    return Boolean(exchange);
  }).toBe(true);
  const response = { ...input, id: 'response', phase: 'response', state: 'capturing', status_code: 200, body_base64: 'e30=' };
  expect((await request.post(producer, { data: response })).status()).toBe(201);

  failStreams = true;
  await page.goto(`/ui${exchange.slice(4)}?phase=response`);
  await expect(page.getByText('Capturing', { exact: true })).toBeVisible();
  await page.getByText('Captured HTTP metadata', { exact: true }).click();
  await expect(page.getByText('Polling', { exact: true })).toBeVisible();
  expect((await request.patch(`${producer}/response/capture`, { data: { chunk_base64: 'Cg==' } })).status()).toBe(200);
  await expect(page.getByText('Received bytes', { exact: true }).locator('xpath=ancestor::dt/following-sibling::dd')).toHaveText('3');
  expect(conditionalReads).toBeGreaterThan(0);

  failStreams = false;
  await expect(page.getByText('Live', { exact: true })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole('tab', { name: 'Response', selected: true })).toBeVisible();
  await expect(page.locator('details').filter({ hasText: 'Captured HTTP metadata' })).toHaveAttribute('open', '');
  expect(byteReads).toBe(0);
});

test('follow a corrected exchange address from its metadata while keeping the response view', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1', 'Requires a local DG API and running capture processor.');

  const instance = `moved-${Date.now()}`;
  const producer = `/api/v1/sources/cortex/instances/${instance}/reviews`;
  const source = '/api/sources/cortex';
  const response = {
    id: 'response', exchange_id: instance, phase: 'response', state: 'capturing', method: 'POST',
    url: 'https://provider.invalid/v1/responses', status_code: 200,
    headers: {
      'X-Codex-Session-Id': [instance + '-response'], 'Thread-Id': ['old-thread'],
      'X-Fixture': Array.from({ length: 30 }, (_, index) => `synthetic metadata ${index}`),
    },
    body_base64: Buffer.from('{"object":"response","output":[]}').toString('base64'),
  };
  expect((await request.post(producer, { data: response })).status()).toBe(201);
  expect((await request.post(producer + '/response/ready', { data: {} })).status()).toBe(200);

  let original = '';
  await expect.poll(async () => {
    const diagnostics = await (await request.get(`${source}/diagnostics`)).json();
    original = diagnostics.items.find((item: { producer_instance_id: string }) =>
      item.producer_instance_id === instance)?.links?.exchange ?? '';
    return Boolean(original);
  }).toBe(true);

  await page.setViewportSize({ width: 950, height: 420 });
  await page.goto(`/ui${original.slice(4)}?phase=response`);
  await expect(page.getByText('Live', { exact: true })).toBeVisible();
  await page.getByText('Captured HTTP metadata', { exact: true }).click();
  const httpMetadata = page.locator('details').filter({ hasText: 'Captured HTTP metadata' });
  await expect(httpMetadata).toHaveAttribute('open', '');
  const anchor = page.getByText('Download Raw', { exact: true });
  await anchor.scrollIntoViewIfNeeded();

  const status = page.waitForResponse(reply => reply.url().endsWith(original) && reply.status() === 409);
  expect((await request.post(producer, { data: {
    ...response, id: 'request', phase: 'request', state: 'pending', status_code: undefined,
    headers: { 'X-Codex-Session-Id': [instance + '-request'], 'Thread-Id': ['corrected-thread'] },
    body_base64: Buffer.from('{"input":"Corrected request"}').toString('base64'),
  } })).status()).toBe(201);

  const moved = await (await status).json();
  await expect(page).toHaveURL(`/ui${moved.links.current.slice(4)}?phase=response`);
  await expect(page.getByRole('tab', { name: 'Response', selected: true })).toBeVisible();
  await expect(httpMetadata).toHaveAttribute('open', '');
  await expect(anchor).toBeInViewport();
  await expect(page.getByText('Live', { exact: true })).toBeVisible();
});

test('refresh Source diagnostics from the Source stream without an exchange subscription', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1', 'Requires a local DG API and running capture processor.');

  const instance = `source-only-${Date.now()}`;
  const producer = `/api/v1/sources/cortex/instances/${instance}/reviews`;
  const capture = {
    id: instance, exchange_id: instance, phase: 'response', state: 'capturing', method: 'POST',
    url: 'https://provider.invalid/v1/responses', status_code: 200, headers: {}, body_base64: 'e30=',
  };
  const streamPaths: string[] = [];
  page.on('request', request => {
    const path = new URL(request.url()).pathname;
    if (path.endsWith('/events')) streamPaths.push(path);
  });

  await page.goto('/ui/sources/cortex/diagnostics');
  await expect(page.getByText('Live', { exact: true })).toBeVisible();
  expect((await request.post(producer, { data: capture })).status()).toBe(201);
  await expect(page.getByRole('link', { name: instance })).toBeVisible({ timeout: 4_000 });
  expect([...new Set(streamPaths)]).toEqual(['/api/sources/cortex/events']);
});

test('revalidate conditionally on tab return and on the connected polling interval', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1', 'Requires a local DG API and running capture processor.');

  const instance = `poll-live-${Date.now()}`;
  const producer = `/api/v1/sources/cortex/instances/${instance}/reviews`;
  expect((await request.post(producer, { data: {
    id: instance, exchange_id: instance, phase: 'response', state: 'capturing', method: 'POST',
    url: 'https://provider.invalid/v1/responses', status_code: 200, headers: {}, body_base64: 'e30=',
  } })).status()).toBe(201);

  const diagnostics = '/api/sources/cortex/diagnostics';
  const conditional = () => page.waitForResponse(reply =>
    new URL(reply.url()).pathname === diagnostics && reply.status() === 304);
  await page.clock.install();
  await page.goto('/ui/sources/cortex/diagnostics');
  await expect(page.getByText('Live', { exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: instance })).toBeVisible();

  const returned = conditional();
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await returned;

  const polled = conditional();
  await page.clock.fastForward(30_000);
  await polled;
  await expect(page.getByText('Live', { exact: true })).toBeVisible();
});

test('refresh a native window after rapid Source publications and keep the selected record', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1', 'Requires a local DG API and running capture processor.');

  const instance = `native-live-${Date.now()}`;
  const producer = `/api/v1/sources/cortex/instances/${instance}/reviews`;
  const model = (index: number) => `${instance}-model-${index}`;
  const capture = (index: number) => request.post(producer, { data: {
    id: `request-${index}`, exchange_id: `exchange-${index}`, phase: 'request', state: 'pending', method: 'POST',
    url: 'https://provider.invalid/v1/responses',
    headers: { 'X-Codex-Session-Id': [instance], 'Thread-Id': ['native-live'] },
    body_base64: Buffer.from(JSON.stringify({ model: model(index), input: `Native fixture ${index}` })).toString('base64'),
  } });

  expect((await capture(0)).status()).toBe(201);
  await page.goto('/ui/sources/cortex/interactions');
  await expect(page.getByText('Live', { exact: true })).toBeVisible();
  const interactions = page.getByRole('grid', { name: 'Interactions' });
  await interactions.getByRole('row', { name: new RegExp(model(0)) }).click();
  const detail = page.getByRole('region', { name: 'Native record' });
  const original = detail.getByRole('link', { name: 'Original request' });
  await expect(original).toBeVisible();
  const originalAddress = await original.getAttribute('href');
  const selected = page.url();

  const published = await Promise.all([capture(1), capture(2), capture(3)]);
  expect(published.map(reply => reply.status())).toEqual([201, 201, 201]);
  await expect(interactions.getByRole('row', { name: new RegExp(model(3)) })).toBeVisible({ timeout: 8_000 });
  await expect(page).toHaveURL(selected);
  await expect(original).toHaveAttribute('href', originalAddress!);
  await page.getByRole('tab', { name: 'Graph' }).click();
  await expect(page.getByRole('group', { name: 'Entity shape legend' })).toBeVisible();
  await expect(original).toHaveAttribute('href', originalAddress!);
});
