import { randomUUID } from 'node:crypto';
import { expect, test, type APIRequestContext } from '@playwright/test';

type Phase = 'request' | 'response';

async function savePhase(
  request: APIRequestContext, source: string, producer: string, exchange: string, phase: Phase,
  { session, replay = false }: { session?: string; replay?: boolean } = {},
) {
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
    method: 'POST', url: 'https://provider.invalid/v1/responses',
    headers: session ? { 'X-Codex-Session-Id': [session], 'Thread-Id': ['late-thread'] } : {},
    content_type: 'application/json', body_base64: Buffer.from(JSON.stringify(body)).toString('base64'),
  } })).status()).toBe(replay ? 200 : 201);
  if (phase === 'response' && !replay) {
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

test('keep a paged capture open through late counterparts, replay and session assignment', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1' || process.env.DG_NAMED_SOURCES_E2E !== '1',
    'Requires a local DG API and capture processor configured with the captures source.');

  const source = 'captures';
  const api = `/api/sources/${source}/captures`;
  const run = randomUUID();
  const exchange = `late-${run}`;
  const requestProducer = `request-${run}`;
  const responseProducer = `response-${run}`;
  const session = `session-${run}`;
  const initial = await request.get(api + '?limit=1');
  expect([200, 404]).toContain(initial.status());
  const initialCount = initial.ok() ? (await initial.json()).page.total : 0;
  const total = `${(initialCount + 4).toLocaleString()} exchanges`;

  await savePhase(request, source, requestProducer, exchange, 'request');
  await savePhase(request, source, responseProducer, exchange, 'response');
  for (const suffix of ['a', 'b']) await savePhase(request, source, requestProducer, `new-${suffix}-${run}`, 'request');

  const firstPage = new URLSearchParams({ catalogue_page: api + '?limit=2' });
  await page.goto(`/ui/sources/${source}/captures?${firstPage}`);
  await page.getByRole('button', { name: 'Next page' }).click();
  await expect(page.getByText('Live', { exact: true })).toBeVisible();
  const grid = page.getByRole('grid', { name: 'Captures', exact: true });
  const duplicates = grid.getByRole('row').filter({ hasText: exchange });
  const requestRow = duplicates.filter({ has: page.getByRole('gridcell', { name: requestProducer, exact: true }) });
  const responseRow = duplicates.filter({ has: page.getByRole('gridcell', { name: responseProducer, exact: true }) });
  const panel = page.getByRole('complementary', { name: 'Exchange details' });
  const requestTab = panel.getByRole('tab', { name: 'Request', exact: true });
  const responseTab = panel.getByRole('tab', { name: 'Response', exact: true });
  const owner = panel.getByRole('link', { name: 'Session', exact: true });
  const sessionPhase = panel.getByRole('link', { name: 'Open phase in session' });
  await expect(duplicates).toHaveCount(2);

  await requestRow.getByRole('button').click();
  await responseTab.click();
  await expect(panel.getByText('Response waiting.', { exact: true })).toBeVisible();
  const waiting = page.url();

  await savePhase(request, source, requestProducer, exchange, 'response');
  await expect(panel.getByText('Try the illustrated atlas', { exact: true })).toBeVisible({ timeout: 4_000 });
  await expect(panel.getByText('Complete', { exact: true })).toBeVisible();
  await expect(requestRow.getByRole('gridcell', { name: 'Complete' })).toBeVisible();
  await expect(responseTab).toHaveAttribute('aria-selected', 'true');

  await savePhase(request, source, requestProducer, exchange, 'response', { replay: true });
  await expect(page).toHaveURL(waiting);
  await expect(requestRow).toHaveAttribute('aria-selected', 'true');
  await expect(duplicates).toHaveCount(2);
  await expect(page.getByText(total, { exact: true })).toBeVisible();
  await expect(panel.getByRole('link', { name: 'Download Raw' })).toBeVisible();
  await expect(owner).toHaveCount(0);
  await expect(sessionPhase).toHaveCount(0);

  await responseRow.getByRole('button').click();
  await expect(responseTab).toHaveAttribute('aria-selected', 'true');
  await requestTab.click();
  await expect(panel.getByText('Request not observed.', { exact: true })).toBeVisible();
  const bookmark = page.url();

  await savePhase(request, source, responseProducer, exchange, 'request', { session });
  await expect(panel.getByText('Find an illustrated book', { exact: true })).toBeVisible({ timeout: 4_000 });
  await expect(owner).toBeVisible({ timeout: 4_000 });
  await expect(sessionPhase).toBeVisible({ timeout: 4_000 });
  await expect(page).toHaveURL(bookmark);
  await expect(responseRow).toHaveAttribute('aria-selected', 'true');
  await expect(requestTab).toHaveAttribute('aria-selected', 'true');
  await expect(duplicates).toHaveCount(2);
  await expect(page.getByText(total, { exact: true })).toBeVisible();

  await page.reload();
  await expect(responseRow).toHaveAttribute('aria-selected', 'true');
  await expect(requestTab).toHaveAttribute('aria-selected', 'true');
  await expect(panel.getByText('Find an illustrated book', { exact: true })).toBeVisible();
  await expect(panel.getByText('Saved phase', { exact: true })).toBeVisible();
  await expect(panel.getByRole('link', { name: 'Capture evidence' })).toBeVisible();
  await responseTab.click();
  await expect(panel.getByText('Try the illustrated atlas', { exact: true })).toBeVisible();
  await expect(panel.getByText('Complete', { exact: true })).toBeVisible();
  const ownerAddress = await owner.getAttribute('href');

  await sessionPhase.click();
  await expect(page.getByRole('tab', { name: 'Response', selected: true })).toBeVisible();
  await expect(page.getByText('Try the illustrated atlas', { exact: true })).toBeVisible();
  await page.goto(bookmark);
  await owner.click();
  await expect(page).toHaveURL(ownerAddress!);
  await expect(page.getByRole('heading', { name: `Session ${session}`, exact: true })).toBeVisible();
});

test('update the selected capture during polling and keep its phase when the stream reconnects', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1', 'Requires a local DG API and running capture processor.');

  const producer = `capture-reconnect-${randomUUID()}`;
  const exchange = `exchange-${producer}`;
  await savePhase(request, 'cortex', producer, exchange, 'request');

  let streamDown = true;
  await page.route('**/api/sources/cortex/events', route => streamDown ? route.abort() : route.continue());
  await page.goto('/ui/sources/cortex/captures');
  const row = page.getByRole('grid', { name: 'Captures' }).getByRole('row').filter({ hasText: exchange });
  await row.getByRole('button').click();
  const panel = page.getByRole('complementary', { name: 'Exchange details' });
  const response = panel.getByRole('tab', { name: 'Response' });
  await response.click();
  await expect(panel.getByText('Response waiting.', { exact: true })).toBeVisible();
  await expect(page.getByText('Polling', { exact: true })).toBeVisible();
  const selected = page.url();

  await savePhase(request, 'cortex', producer, exchange, 'response');
  await expect(panel.getByText('Try the illustrated atlas', { exact: true })).toBeVisible();

  streamDown = false;
  await expect(page.getByText('Live', { exact: true })).toBeVisible({ timeout: 15_000 });
  await expect(page).toHaveURL(selected);
  await expect(row).toHaveCount(1);
  await expect(row).toHaveAttribute('aria-selected', 'true');
  await expect(response).toHaveAttribute('aria-selected', 'true');
  await expect(panel.getByText('Complete', { exact: true })).toBeVisible();
});

test('canonicalize a direct response-only capture bookmark before its request arrives', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1', 'Requires a local DG API and running capture processor.');

  const producer = `capture-bookmark-${randomUUID()}`;
  const exchange = 'response-first';
  await savePhase(request, 'cortex', producer, exchange, 'response');
  const selected = `${producer}:${Buffer.from(exchange).toString('base64url')}`;
  const params = new URLSearchParams({ selected });
  await page.goto('/ui/sources/cortex/captures?' + params);
  const panel = page.getByRole('complementary', { name: 'Exchange details' });
  const response = panel.getByRole('tab', { name: 'Response' });
  await expect(response).toHaveAttribute('aria-selected', 'true');
  params.set('phase', 'response');
  const bookmark = '/ui/sources/cortex/captures?' + params;
  await expect(page).toHaveURL(bookmark);

  await savePhase(request, 'cortex', producer, exchange, 'request');
  await expect.poll(async () => {
    const detail = await request.get(`/api/sources/cortex/captures/${selected}`);
    return (await detail.json()).data.phases.request.saved;
  }).toBe(true);
  await expect(page).toHaveURL(bookmark);
  await page.reload();
  await expect(response).toHaveAttribute('aria-selected', 'true');
});
