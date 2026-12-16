import { randomUUID } from 'node:crypto';
import { expect, test, type APIRequestContext } from '@playwright/test';

import { captureFixture } from './fixtures/session-capture';

// Point DG_UI_URL at a DG API serving the built UI with a running capture worker.
// Set DG_SOURCE_REGISTRATION_E2E=1 for the sender scenario. On a fresh database
// configured with DG_CORTEX_SOURCE_NAMES='{"cortex":"Bookshop pilot"}', set
// DG_BOOKSHOP_BOOKMARK_E2E=1 to also run the legacy bookmark scenario in isolation.

function register(request: APIRequestContext, sender: { id: string; name: string }, producer: string) {
  return request.put(`/api/v1/sources/${sender.id}/instances/${producer}`, { data: { display_name: sender.name } });
}

test('show distinct registered Cortex senders before traffic and keep their captures isolated after restart', async ({ page, request }) => {
  test.skip(process.env.DG_SOURCE_REGISTRATION_E2E !== '1', 'Requires a disposable DG API and running capture processor.');

  const suffix = randomUUID();
  const first = { id: `registration-a-${suffix}`, name: `Registration A ${suffix}` };
  const second = { id: `registration-b-${suffix}`, name: `Registration B ${suffix}` };
  const originalProducer = 'original-producer';
  const restartedProducer = 'restarted-producer';
  await page.goto('/ui/sources');
  await expect(page.getByRole('status', { name: 'Source refresh' })).toContainText('Live');
  const catalogue = page.getByRole('grid', { name: 'Sources', exact: true });
  await expect(catalogue.or(page.getByText('No sources observed.', { exact: true }))).toBeVisible();
  const rowFor = (name: string) => catalogue.getByRole('row').filter({
    has: page.getByRole('button', { name, exact: true }),
  });
  await expect(rowFor(first.name)).toHaveCount(0);
  await expect(rowFor(second.name)).toHaveCount(0);

  // Reuse the same producer ID in both scopes. The Source ID identifies the sender.
  expect((await register(request, first, originalProducer)).status()).toBe(201);
  await expect(rowFor(first.name).getByRole('gridcell')).toHaveText([first.name, 'Cortex', '0 sessions', '—']);
  expect((await register(request, second, originalProducer)).status()).toBe(201);
  await expect(rowFor(second.name).getByRole('gridcell')).toHaveText([second.name, 'Cortex', '0 sessions', '—']);

  await rowFor(first.name).getByRole('button', { name: first.name, exact: true }).click();
  const details = page.getByRole('complementary', { name: 'Source details' });
  await expect(details.getByRole('heading', { name: first.name })).toBeVisible();
  await expect(details.getByRole('term').filter({ hasText: /^Source ID$/ }).locator('xpath=following-sibling::dd[1]'))
    .toHaveText(first.id);
  await expect(details.locator('time')).toHaveCount(0);
  await details.getByRole('link', { name: 'Open source' }).click();
  await expect(page).toHaveURL(`/ui/sources/${first.id}/sessions`);
  await expect(page.getByRole('heading', { name: first.name })).toBeVisible();
  await expect(page.getByText('No sessions observed.')).toBeVisible();

  const views = page.getByRole('navigation', { name: 'Source views' });
  await expect(views.getByRole('link', { name: 'Sessions' })).toHaveAttribute('aria-current', 'page');
  await views.getByRole('link', { name: 'Entities' }).click();
  await expect(page.getByText('No entities observed.')).toBeVisible();
  await views.getByRole('link', { name: 'Captures' }).click();
  await expect(page.getByText('No captures observed.')).toBeVisible();
  await expect(page.getByText('0 exchanges', { exact: true })).toBeVisible();
  await expect(page.getByRole('status', { name: 'Source refresh' })).toContainText('Live');

  expect((await register(request, first, restartedProducer)).status()).toBe(201);
  expect((await register(request, first, restartedProducer)).status()).toBe(200);
  const source = await request.get(`/api/sources/${first.id}`);
  expect(source.status()).toBe(200);
  expect((await source.json()).data).toMatchObject({
    id: first.id, display_name: first.name, first_observed_at: null, last_observed_at: null,
    counts: { producer_instances: 2, sessions: 0, captures: 0, exchanges: 0 },
  });
  await expect(page.getByText('No captures observed.')).toBeVisible();

  const exchange = 'post-restart-exchange';
  const session = 'post-restart-session';
  const capture = captureFixture(request, restartedProducer);
  const captureStarted = Date.now();
  await capture(first.id, session, exchange, 'post-restart-thread', 'registration-fixture');
  const captures = page.getByRole('grid', { name: 'Captures', exact: true });
  const captureRow = captures.getByRole('row').filter({ has: page.getByRole('button', { name: exchange, exact: true }) });
  await expect(captureRow.getByRole('gridcell', { name: restartedProducer, exact: true })).toBeVisible();
  await expect(page.getByText('1 exchange', { exact: true })).toBeVisible();
  await views.getByRole('link', { name: 'Sessions' }).click();
  await expect(page.getByRole('grid', { name: 'Sessions', exact: true })
    .getByRole('button', { name: session, exact: true })).toBeVisible();

  await page.getByRole('link', { name: 'Back to sources' }).click();
  await expect(rowFor(first.name).getByRole('gridcell', { name: '1 session', exact: true })).toBeVisible();
  await expect(rowFor(first.name).locator('time')).toBeVisible();
  const observedAt = (await rowFor(first.name).locator('time').getAttribute('datetime'))!;
  const observed = Date.parse(observedAt);
  expect(observed).toBeGreaterThanOrEqual(captureStarted);
  expect(observed).toBeLessThanOrEqual(Date.now());
  await expect(details.locator('time')).toHaveCount(2);
  await expect(details.locator('time').nth(0)).toHaveAttribute('datetime', observedAt);
  await expect(details.locator('time').nth(1)).toHaveAttribute('datetime', observedAt);
  await expect(rowFor(second.name).getByRole('gridcell')).toHaveText([second.name, 'Cortex', '0 sessions', '—']);
  await rowFor(second.name).getByRole('button', { name: second.name, exact: true }).click();
  await details.getByRole('link', { name: 'Open source' }).click();
  await expect(page).toHaveURL(`/ui/sources/${second.id}/sessions`);
  await expect(page.getByText('No sessions observed.')).toBeVisible();
  await views.getByRole('link', { name: 'Captures' }).click();
  await expect(page.getByText('No captures observed.')).toBeVisible();
});

test('keep the configured Bookshop bookmark and existing capture after another sender registers', async ({ page, request }) => {
  test.skip(process.env.DG_BOOKSHOP_BOOKMARK_E2E !== '1',
    'Requires a fresh disposable DG API and capture processor with cortex configured as Bookshop pilot.');

  const legacySource = '/api/sources/cortex';
  const suffix = randomUUID();
  const capture = captureFixture(request, `legacy-${suffix}`);
  await capture('cortex', 'legacy-bookshop-session', 'legacy-bookshop-exchange', 'legacy-bookshop-thread', 'legacy-fixture');
  await expect.poll(async () => {
    const captures = await request.get(`${legacySource}/captures`);
    if (!captures.ok()) return [];
    return (await captures.json()).items.map((item: { reported_id: string }) => item.reported_id);
  }).toEqual(['legacy-bookshop-exchange']);

  await page.goto('/ui/sources/cortex');
  await expect(page).toHaveURL('/ui/sources/cortex/sessions');
  await expect(page.getByRole('heading', { name: 'Bookshop pilot', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'legacy-bookshop-session', exact: true })).toBeVisible();
  const bookmark = page.url();
  const readCaptures = async () => {
    const response = await request.get(`${legacySource}/captures`);
    expect(response.status()).toBe(200);
    return response.json();
  };
  const before = await readCaptures();
  const newSender = { id: `registration-legacy-${suffix}`, name: 'Another Cortex sender' };
  expect((await register(request, newSender, 'original-producer')).status()).toBe(201);

  await page.goto(bookmark);
  await expect(page.getByRole('heading', { name: 'Bookshop pilot', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'legacy-bookshop-session', exact: true })).toBeVisible();
  await page.getByRole('navigation', { name: 'Source views' }).getByRole('link', { name: 'Captures' }).click();
  await expect(page.getByText('1 exchange', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'legacy-bookshop-exchange', exact: true })).toBeVisible();
  expect(await readCaptures()).toEqual(before);
});
