import { randomUUID } from 'node:crypto';
import { expect, test, type APIRequestContext } from '@playwright/test';

type Phase = 'request' | 'response';

async function savePhase(request: APIRequestContext, source: string, producer: string, exchange: string, phase: Phase) {
  const reviews = `/api/v1/sources/${source}/instances/${producer}/reviews`;
  const phaseId = `${Buffer.from(exchange).toString('base64url').slice(0, 110)}-${phase}`;
  const body = phase === 'request'
    ? { model: 'capture-model', input: 'Find an illustrated book' }
    : { object: 'response', output: [{ type: 'message', role: 'assistant', content: [
      { type: 'output_text', text: 'Try the illustrated atlas' },
    ] }] };
  expect((await request.post(reviews, { data: {
    id: phaseId, exchange_id: exchange, phase,
    state: phase === 'request' ? 'pending' : 'capturing',
    method: 'POST', url: 'https://provider.invalid/v1/responses', headers: {},
    content_type: 'application/json', body_base64: Buffer.from(JSON.stringify(body)).toString('base64'),
  } })).status()).toBe(201);
  if (phase === 'response') {
    expect((await request.post(`${reviews}/${phaseId}/ready`, { data: {} })).status()).toBe(200);
  }
  return phaseId;
}

test('compare both saved phases of an unassigned exchange and reopen its evidence from a bookmark', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1', 'Requires a local DG API and running capture processor.');

  const producer = `browser-captures-${randomUUID()}`;
  const exchange = `pair-${producer}`;
  await savePhase(request, 'cortex', producer, exchange, 'request');
  const responseId = await savePhase(request, 'cortex', producer, exchange, 'response');

  await page.goto('/ui/sources/cortex');
  const heading = page.getByRole('heading', { level: 2 }).first();
  const sourceName = await heading.textContent();
  const navigation = page.getByRole('navigation', { name: 'Source views', exact: true });
  await expect(navigation.getByRole('link')).toHaveText(['Sessions', 'Entities', 'Captures']);
  await navigation.getByRole('link', { name: 'Captures' }).click();
  await expect(navigation.getByRole('link', { name: 'Captures' })).toHaveAttribute('aria-current', 'page');
  await expect(heading).toHaveText(sourceName!);
  const grid = page.getByRole('grid', { name: 'Captures', exact: true });
  const row = grid.getByRole('row').filter({ hasText: exchange });
  await expect(row).toHaveCount(1);
  await row.getByRole('gridcell', { name: producer, exact: true }).click();
  const panel = page.getByRole('complementary', { name: 'Exchange details' });
  await expect(panel.getByRole('tab', { name: 'Request' })).toHaveAttribute('aria-selected', 'true');
  await expect(panel.getByText('Find an illustrated book', { exact: true })).toBeVisible();
  await expect(panel.getByRole('link', { name: 'Download Raw' })).toBeVisible();
  await panel.getByRole('tab', { name: 'Response' }).click();
  await expect(panel.getByText('Try the illustrated atlas', { exact: true })).toBeVisible();
  const bookmark = page.url();
  await page.goto('/ui/sources');
  await page.goto(bookmark);
  await expect(panel.getByRole('tab', { name: 'Response' })).toHaveAttribute('aria-selected', 'true');
  await expect(panel.getByText('Try the illustrated atlas', { exact: true })).toBeVisible();
  await panel.getByRole('link', { name: 'Capture evidence' }).click();
  await expect(page.getByRole('heading', { name: `Diagnostic ${responseId}` })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Download Raw' })).toBeVisible();
});

test('paginate exchange pairs and open either kind of partial capture independently', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1' || process.env.DG_NAMED_SOURCES_E2E !== '1',
    'Requires a local DG API and capture processor configured with the captures source.');

  const source = 'captures';
  const run = randomUUID();
  const first = `old-${run}`;
  const second = `new-${run}`;
  const shared = `Atlas/édition:#? ${run}`;
  const extra = `middle-${run}`;
  const responseOnly = `response-${run}`;
  const api = `/api/sources/${source}/captures`;
  const existing = await request.get(api + '?limit=1');
  const existingCount = existing.ok() ? (await existing.json()).page.total : 0;

  await savePhase(request, source, first, shared, 'request');
  await savePhase(request, source, second, shared, 'request');
  await savePhase(request, source, second, extra, 'request');
  await savePhase(request, source, second, responseOnly, 'response');
  await savePhase(request, source, first, shared, 'response');

  await page.goto(`/ui/sources/${source}`);
  const navigation = page.getByRole('navigation', { name: 'Source views', exact: true });
  await navigation.getByRole('link', { name: 'Captures' }).click();
  await expect(page).toHaveURL(`/ui/sources/${source}/captures`);
  const url = new URL(page.url());
  url.searchParams.set('catalogue_page', api + '?limit=2');
  await page.goto(url.href);

  const grid = page.getByRole('grid', { name: 'Captures', exact: true });
  const panel = page.getByRole('complementary', { name: 'Exchange details' });
  const total = `${(existingCount + 4).toLocaleString()} exchanges`;
  await expect(page.getByText(total, { exact: true })).toBeVisible();
  const responseRow = grid.getByRole('row').filter({ hasText: responseOnly });
  await expect(responseRow).toBeVisible();
  await expect(grid.getByRole('row').filter({ hasText: extra })).toBeVisible();
  await expect(grid.getByRole('row').filter({ hasText: shared })).toHaveCount(0);

  await responseRow.getByRole('button').click();
  await expect(panel.getByRole('tab', { name: 'Response' })).toHaveAttribute('aria-selected', 'true');
  await expect(panel.getByText('Complete', { exact: true })).toBeVisible();
  await panel.getByRole('tab', { name: 'Request' }).click();
  await expect(panel.getByText('Request not observed.', { exact: true })).toBeVisible();
  await panel.getByRole('button', { name: 'Close details' }).click();
  await expect(responseRow.getByRole('button')).toBeFocused();

  await page.getByRole('button', { name: 'Next page' }).click();
  await expect(page.getByText(total, { exact: true })).toBeVisible();
  const sharedRows = grid.getByRole('row').filter({ hasText: shared });
  await expect(sharedRows).toHaveCount(2);
  const requestRow = sharedRows.filter({ has: page.getByRole('gridcell', { name: second, exact: true }) });
  await requestRow.getByRole('gridcell', { name: second, exact: true }).click();
  await expect(panel.getByRole('tab', { name: 'Request' })).toHaveAttribute('aria-selected', 'true');
  await expect(panel.getByText('Find an illustrated book', { exact: true })).toBeVisible();
  await panel.getByRole('tab', { name: 'Response' }).click();
  await expect(panel.getByText('Response waiting.', { exact: true })).toBeVisible();

  const pairedRow = sharedRows.filter({ has: page.getByRole('gridcell', { name: first, exact: true }) });
  await pairedRow.getByRole('gridcell', { name: first, exact: true }).click();
  await expect(panel.getByRole('tab', { name: 'Request' })).toHaveAttribute('aria-selected', 'true');
  await panel.getByRole('tab', { name: 'Response' }).click();
  await expect(panel.getByText('Try the illustrated atlas', { exact: true })).toBeVisible();
  await page.reload();
  await expect(pairedRow).toHaveAttribute('aria-selected', 'true');
  await expect(panel.getByRole('tab', { name: 'Response' })).toHaveAttribute('aria-selected', 'true');
  await expect(panel.getByText('Try the illustrated atlas', { exact: true })).toBeVisible();
});
