import { expect, test } from '@playwright/test';

test('inspect shared models and tool evidence at source and session scope', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1' || process.env.DG_NAMED_SOURCES_E2E !== '1',
    'Requires the capture worker and the named Cortex sources.');

  const instance = 'entities-' + Date.now();
  const withoutCall = instance + '-offered';
  const withCall = instance + '-called';
  const sharedTool = 'lookup-' + instance;
  const callOnlyTool = 'calculate-' + instance;
  const reportedOnlyTool = 'history-' + instance;
  const otherSourceTool = 'support-' + instance;
  const model = 'model-' + instance;
  const call = (name: string) => ({
    type: 'function_call', id: 'item-' + name, call_id: 'call-' + name, name, arguments: '{}',
  });
  async function capture(source: string, session: string, exchange: string, description: string, calls: string[] = []) {
    const reviews = `/api/v1/sources/${source}/instances/${instance}/reviews`;
    const fields = {
      exchange_id: exchange, method: 'POST', url: 'https://provider.invalid/v1/responses',
      headers: {
        'User-Agent': ['codex/1.0'],
        'X-Codex-Turn-Metadata': [JSON.stringify({ session_id: session, thread_id: 'root', turn_id: exchange })],
      },
    };
    const body = (value: unknown) => Buffer.from(JSON.stringify(value)).toString('base64');
    expect((await request.post(reviews, { data: {
      ...fields, id: exchange + '-request', phase: 'request', state: 'pending',
      body_base64: body({ model, input: calls.length ? [
        { type: 'message', role: 'user', content: description },
        call(reportedOnlyTool),
      ] : description, tools: [
        { type: 'function', name: sharedTool, description },
        ...(source === 'support-staging' ? [{ type: 'function', name: otherSourceTool }] : []),
      ] }),
    } })).status()).toBe(201);
    if (calls.length === 0) return;
    const responseId = exchange + '-response';
    expect((await request.post(reviews, { data: {
      ...fields, id: responseId, phase: 'response', state: 'capturing', status_code: 200, content_type: 'application/json',
      body_base64: body({ object: 'response', id: exchange, model, status: 'completed', output: calls.map(call) }),
    } })).status()).toBe(201);
    expect((await request.post(`${reviews}/${responseId}/ready`, { data: {} })).status()).toBe(200);
  }

  const offeredExchange = instance + '-first';
  const calledExchange = instance + '-second';
  await capture('cortex', withoutCall, offeredExchange, 'Offered for browsing');
  await capture('cortex', withCall, calledExchange, 'Offered for checking out', [sharedTool, callOnlyTool]);
  await capture('support-staging', withCall, calledExchange, 'Offered for support');

  await page.goto('/ui/sources/cortex');
  const sessions = page.getByRole('grid', { name: 'Sessions' });
  await sessions.getByRole('row').filter({ hasText: withoutCall }).dblclick();
  const tabs = page.getByRole('navigation', { name: 'Session views' });
  await expect(tabs.getByRole('link').first()).toHaveText('Threads');
  await expect(tabs.getByRole('link').nth(1)).toHaveText('Entities');
  await tabs.getByRole('link', { name: 'Entities', exact: true }).click();

  const entities = page.getByRole('grid', { name: 'Entities' });
  const row = (name: string) => entities.getByRole('row').filter({ has: page.getByText(name, { exact: true }) });
  await expect(row(model)).toHaveCount(1);
  await expect(row(sharedTool)).toContainText('Declared only');
  await expect(row(callOnlyTool)).toHaveCount(0);
  await expect(row(otherSourceTool)).toHaveCount(0);
  const details = page.getByRole('region', { name: 'Native record' });
  await row(sharedTool).click();
  await expect(details.getByRole('heading', { name: 'Session evidence (1)' })).toBeVisible();
  await expect(details.getByText('Declared only', { exact: true })).toBeVisible();
  const offerBookmark = page.url();
  await page.reload();
  await details.getByRole('link', { name: 'Captured item' }).click();
  await expect(page.getByRole('heading', { name: 'Exchange ' + offeredExchange })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Captured item' })).toBeVisible();
  await expect(page.getByText('Offered for browsing', { exact: false }).first()).toBeVisible();
  await page.goBack();
  await expect(page).toHaveURL(offerBookmark);

  await page.getByRole('link', { name: 'Back to sessions' }).click();
  await sessions.getByRole('row').filter({ hasText: withCall }).dblclick();
  await tabs.getByRole('link', { name: 'Entities', exact: true }).click();
  await expect(row(sharedTool)).toHaveCount(1);
  await expect(row(callOnlyTool)).toHaveCount(1);
  await expect(row(reportedOnlyTool)).toHaveCount(1);
  await expect(row(otherSourceTool)).toHaveCount(0);
  await expect(entities.getByText('Declared only', { exact: true })).toHaveCount(0);

  await row(sharedTool).click();
  await expect(details.getByRole('heading', { name: 'Session evidence (2)' })).toBeVisible();
  await expect(details.getByRole('link', { name: 'Original request' })).toHaveCount(1);
  await details.getByRole('link', { name: 'Original response' }).click();
  await expect(page.getByRole('heading', { name: 'Exchange ' + calledExchange })).toBeVisible();
  await page.goBack();

  await row(callOnlyTool).click();
  await expect(details.getByRole('heading', { name: 'Session evidence (1)' })).toBeVisible();
  await expect(details.getByRole('link', { name: 'Original response' })).toBeVisible();
  await row(reportedOnlyTool).click();
  await expect(details.getByRole('heading', { name: 'Session evidence (1)' })).toBeVisible();
  await expect(details.getByRole('link', { name: 'Original request' })).toBeVisible();

  await row(model).click();
  await expect(details.getByRole('heading', { name: 'Session evidence (2)' })).toBeVisible();
  const modelBookmark = new URL(page.url());
  const modelDetail = modelBookmark.searchParams.get('record')!;
  const detailPage = await (await request.get(modelDetail + '?evidence_limit=1')).json();
  const nextEvidence = new URL(modelBookmark);
  nextEvidence.searchParams.set('evidence_page', detailPage.links.evidence_next);
  await page.goto(nextEvidence.href);
  await expect(details.getByRole('link', { name: 'Original request' })).toHaveCount(0);
  await details.getByRole('link', { name: 'Original response' }).click();
  await expect(page.getByRole('heading', { name: 'Exchange ' + calledExchange })).toBeVisible();

  const source = '/api/sources/cortex';
  const sourceModels: { id: string }[] = [];
  const sourceTools: { id: string }[] = [];
  let next = source + '/entities?limit=500';
  while (next) {
    const catalogue = await (await request.get(next)).json();
    for (const entry of catalogue.items) {
      if (entry.display_name === model) sourceModels.push(entry);
      if (entry.display_name === sharedTool) sourceTools.push(entry);
      expect(entry.display_name).not.toBe(otherSourceTool);
    }
    next = catalogue.links.next;
  }
  expect(sourceModels).toHaveLength(1);
  expect(sourceTools).toHaveLength(1);

  await page.goto(`/ui/sources/cortex/entities?record=${source}/entities/${sourceTools[0].id}`);
  await expect(page.getByRole('heading', { name: 'Bookshop pilot' })).toBeVisible();
  await expect(details.getByRole('heading', { name: 'Source evidence (3)' })).toBeVisible();
  await expect(details.getByText('Declared only', { exact: true })).toHaveCount(0);
  await expect(details.getByRole('link', { name: 'Original request' })).toHaveCount(2);
  await page.goto(`/ui/sources/cortex/entities/${sourceModels[0].id}`);
  await expect(details.getByRole('heading', { name: 'Source evidence (3)' })).toBeVisible();

  await page.goto('/ui/sources/support-staging');
  await expect(page.getByRole('heading', { name: 'Support staging' })).toBeVisible();
  await sessions.getByRole('row').filter({ hasText: withCall }).dblclick();
  await tabs.getByRole('link', { name: 'Entities', exact: true }).click();
  await expect(row(otherSourceTool)).toContainText('Declared only');
  await expect(row(callOnlyTool)).toHaveCount(0);
  await expect(row(sharedTool)).toContainText('Declared only');
  await row(sharedTool).click();
  await expect(details.getByRole('heading', { name: 'Session evidence (1)' })).toBeVisible();
  const supportToolDetail = new URL(page.url()).searchParams.get('record')!;
  const wrongTool = supportToolDetail.replace(/[^/]+$/, sourceTools[0].id);
  expect((await request.get(wrongTool)).status()).toBe(404);
  await details.getByRole('link', { name: 'Captured item' }).click();
  await expect(page.getByRole('heading', { name: 'Exchange ' + calledExchange })).toBeVisible();
  await expect(page.getByText('Offered for support', { exact: false }).first()).toBeVisible();
});
