import { expect, test } from '@playwright/test';

test('inspect and download exact extracted text while retaining a stale selection', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1', 'Requires a local DG API and running capture processor.');

  const instance = `value-browser-${Date.now()}`;
  const collection = `/api/v1/sources/cortex/instances/${instance}/reviews`;
  const instructions = `Inspect the synthetic fixture. ${'0123456789'.repeat(1200)} END`;
  const body = {
    instructions,
    input: [
      { type: 'function_call_output', call_id: 'literal-output', output: '{"supplied":true}' },
      { type: 'function_call_output', call_id: 'large-integer', output: { count: '__exact__' } },
    ],
    client_metadata: {
      'x-codex-turn-metadata': JSON.stringify({ session_id: instance, thread_id: 'browser-thread' }),
    },
  };
  const created = await request.post(collection, { data: {
    id: 'typed-request', exchange_id: 'typed-exchange', phase: 'request',
    state: 'pending', method: 'POST', url: 'https://provider.invalid/v1/responses',
    headers: {}, body_base64: Buffer.from(JSON.stringify(body).replace('"__exact__"', '9007199254740993')).toString('base64'),
  } });
  expect(created.status()).toBe(201);
  const responseBody = { object: 'response', output: [
    { type: 'message', role: 'assistant', content: 'Selected response fixture' },
  ] };
  const createdResponse = await request.post(collection, { data: {
    id: 'typed-response', exchange_id: 'typed-exchange', phase: 'response',
    state: 'capturing', method: 'POST', url: 'https://provider.invalid/v1/responses', status_code: 200,
    headers: { 'Content-Type': ['application/json'] },
    body_base64: Buffer.from(JSON.stringify(responseBody)).toString('base64'),
  } });
  expect(createdResponse.status()).toBe(201);
  expect((await request.post(collection + '/typed-response/ready', { data: {} })).status()).toBe(200);
  let exchange: string | undefined;
  await expect.poll(async () => {
    const result = await request.get('/api/sources/cortex/diagnostics');
    const data = await result.json();
    const saved = data.items.filter((item: { producer_instance_id: string; links: Record<string, string> }) =>
      item.producer_instance_id === instance && item.links.content,
    );
    exchange = saved[0]?.links.exchange;
    return saved.length === 2;
  }).toBe(true);

  const transfers: string[] = [];
  page.on('request', outgoing => {
    if (new URL(outgoing.url()).pathname.includes('/values/')) transfers.push(outgoing.url());
  });
  await page.goto(exchange!.replace(/^\/api\//, '/ui/'));
  await expect(page.getByText(/Preview shortened/)).toBeVisible();
  await expect(page.getByText(instructions, { exact: true })).toHaveCount(0);
  expect(transfers).toHaveLength(0);

  await page.getByRole('button', { name: 'Open full Text' }).click();
  const selection = page.getByRole('region', { name: 'Selected content' });
  await expect(selection.getByText(instructions, { exact: true })).toBeVisible();
  expect(transfers).toHaveLength(1);
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    selection.getByRole('button', { name: 'Download extracted text' }).click(),
  ]);
  const stream = await download.createReadStream();
  const chunks: Buffer[] = [];
  for await (const chunk of stream!) chunks.push(chunk);
  expect(Buffer.concat(chunks).toString()).toBe(instructions);

  await page.reload();
  await expect(selection.getByText(instructions, { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Inspect item' }).first().click();
  await expect(selection.getByRole('button', { name: 'Open full Text' })).toBeVisible();
  await page.reload();
  await expect(selection.getByRole('button', { name: 'Open full Text' })).toBeVisible();
  await page.goBack();
  await expect(selection.getByText(instructions, { exact: true })).toBeVisible();
  await page.goForward();
  await expect(selection.getByRole('button', { name: 'Open full Text' })).toBeVisible();
  await page.getByRole('tab', { name: 'Response' }).click();
  await expect(selection).toHaveCount(0);
  await page.getByRole('button', { name: 'Open full Text' }).click();
  await expect(selection.getByText('Selected response fixture')).toBeVisible();
  await page.getByRole('tab', { name: 'Request' }).click();
  await expect(selection.getByRole('button', { name: 'Open full Text' })).toBeVisible();
  await page.reload();
  await expect(selection.getByRole('button', { name: 'Open full Text' })).toBeVisible();
  await page.getByRole('tab', { name: 'Response' }).click();
  await expect(selection.getByText('Selected response fixture')).toBeVisible();
  await page.goBack();
  await expect(selection.getByRole('button', { name: 'Open full Text' })).toBeVisible();
  await selection.getByRole('button', { name: 'Close selection' }).click();
  await expect(selection).toHaveCount(0);
  await page.reload();
  await expect(selection).toHaveCount(0);

  await page.getByRole('button', { name: 'Open full Reported output' }).nth(1).click();
  await expect(selection.getByText(/9007199254740993/)).toBeVisible();

  await page.route('**/values/*?expected_change_token=*', route => {
    const url = new URL(route.request().url());
    url.searchParams.set('expected_change_token', 'previous-content-token');
    return route.continue({ url: url.toString() });
  });
  await page.getByRole('button', { name: 'Open full Reported output' }).first().click();
  await expect(selection.getByRole('heading', { name: 'Full value' })).toBeVisible();
  await expect(selection.getByText('The scoped read has changed.')).toBeVisible();
  await expect(selection.getByRole('button', { name: 'Refresh current content' })).toBeVisible();
});


test('restore a content continuation and its selected item from the URL', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1', 'Requires a local DG API and running capture processor.');

  const instance = `paging-browser-${Date.now()}`;
  const collection = `/api/v1/sources/cortex/instances/${instance}/reviews`;
  const body = {
    input: Array.from({ length: 105 }, (_, index) => ({
      type: 'message', role: 'user', content: `Synthetic content item ${index}`,
    })),
  };
  const created = await request.post(collection, { data: {
    id: 'paged-request', exchange_id: 'paged-exchange', phase: 'request',
    state: 'pending', method: 'POST', url: 'https://provider.invalid/v1/responses',
    headers: { 'X-Codex-Session-Id': [instance], 'Thread-Id': ['browser-thread'] },
    body_base64: Buffer.from(JSON.stringify(body)).toString('base64'),
  } });
  expect(created.status()).toBe(201);
  let exchange: string | undefined;
  await expect.poll(async () => {
    const data = await (await request.get('/api/sources/cortex/diagnostics')).json();
    exchange = data.items.find((item: { producer_instance_id: string; links: Record<string, string> }) =>
      item.producer_instance_id === instance && item.links.content,
    )?.links.exchange;
    return Boolean(exchange);
  }).toBe(true);

  await page.goto(exchange!.replace(/^\/api\//, '/ui/'));
  await expect(page.getByText('Synthetic content item 0', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Next page' }).click();
  await expect(page.getByText('Synthetic content item 104', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Inspect item' }).last().click();
  const selection = page.getByRole('region', { name: 'Selected content' });
  await expect(selection.getByText('Synthetic content item 104', { exact: true })).toBeVisible();

  await page.reload();
  await expect(selection.getByText('Synthetic content item 104', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'First page' })).toBeVisible();
  await page.goBack();
  await expect(selection).toHaveCount(0);
  await expect(page.getByText('Synthetic content item 104', { exact: true })).toBeVisible();
  await page.goBack();
  await expect(page.getByText('Synthetic content item 0', { exact: true })).toBeVisible();
  await expect(page.getByText('Synthetic content item 104', { exact: true })).toHaveCount(0);
});
