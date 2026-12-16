import { expect, test } from '@playwright/test';

test('Source graph keeps its coherent endpoints and selected interaction during Retry', async ({ page }) => {
  const source = '/api/sources/cortex';
  const interactionUrl = source + '/interactions/selected';
  const endpoints = [
    { id: 'a', kind: 'agent', display_name: 'Captured agent', natural_key: 'agent', detected_from: 'cortex' },
    { id: 'm', kind: 'llm', display_name: 'Captured model', natural_key: 'model', detected_from: 'cortex' },
  ];
  const interaction = {
    id: 'selected', summary: 'Selected exchange', trace_id: 'internal', caller_entity_id: 'a', callee_entity_id: 'm',
    parent_interaction_id: null, legs: [{ leg_type: 'request', seq: 1, payload_hash: null, occurred_at: null }],
    duration_seconds: null, any_error: null, span_count: 0, anchor_count: 0,
  };
  let matchedAttempts = 0;
  let publishBetweenReads = false;
  await page.route('**/api/sources/cortex**', async route => {
    const url = new URL(route.request().url());
    const requested = url.pathname;
    if (requested === source) {
      await route.fulfill({ json: { data: { id: 'cortex', reported_id: 'cortex' }, links: {
        interactions: source + '/interactions', entities: source + '/entities',
      } } });
    } else if (requested === source + '/interactions') {
      await route.fulfill({ json: { items: [interaction], change_token: 'published', interaction_window: 'window',
        source_facts: { selected: { links: { detail: interactionUrl } } },
        links: { entities: source + '/entities?interaction_window=window' },
      } });
    } else if (requested === source + '/entities' && url.searchParams.has('interaction_window')) {
      matchedAttempts++;
      if (publishBetweenReads) {
        await route.fulfill({ status: 409, json: { error: { code: 'read_changed', message: 'The scoped read has changed.' } } });
      } else {
        await route.fulfill({ json: { items: endpoints, change_token: 'published', interaction_window: 'window',
          links: {}, source_facts: {},
        } });
      }
    } else if (requested === interactionUrl) {
      await route.fulfill({ json: { data: interaction, links: {}, source_facts: {
        selected: { id: interaction.id, evidence: { count: 1, items: [{ id: 'message', evidence_kind: 'captured',
          origin_leg: 'request', links: { leg: source + '/sessions/s/threads/t/exchanges/e/request' },
        }] } },
      } } });
    } else {
      await route.fulfill({ status: 404, json: {} });
    }
  });

  await page.goto('/ui/sources/cortex/interactions');
  const matching = page.getByRole('grid', { name: 'Interactions' });
  await expect(matching.getByText('Captured model')).toBeVisible();
  await matching.getByText('Captured model').click();
  await expect(page.getByRole('heading', { name: 'Selected exchange' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Original request' })).toHaveAttribute('href', /exchanges\/e\?phase=request$/);
  const selectedUrl = page.url();

  publishBetweenReads = true;
  await page.getByRole('button', { name: 'Refresh graph' }).click();
  await expect(page.getByText('Updating', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Retry graph' })).toBeEnabled();
  expect(matchedAttempts).toBe(4);
  await expect(matching.getByText('Captured model')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Selected exchange' })).toBeVisible();
  await expect(page).toHaveURL(selectedUrl);

  publishBetweenReads = false;
  await page.getByRole('button', { name: 'Retry graph' }).click();
  await expect(page.getByText('Updating', { exact: true })).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Selected exchange' })).toBeVisible();
  await page.getByRole('tab', { name: 'Diagram' }).click();
  await expect(page.getByRole('img', { name: /Interaction sequence diagram: 2 participants/ })).toBeVisible();
  await page.getByRole('tab', { name: 'Graph' }).click();
  await expect(page.getByRole('group', { name: 'Entity shape legend' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Selected exchange' })).toBeVisible();

  const bookmark = new URL(selectedUrl);
  bookmark.pathname = '/ui/sources/cortex';
  bookmark.searchParams.set('native_view', 'graph');
  await page.goto(bookmark.href);
  await expect(page.getByRole('group', { name: 'Entity shape legend' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Selected exchange' })).toBeVisible();
});

test('Source entity catalogue opens a declaration-only tool and its original item', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1', 'Requires a local DG API and running capture processor.');
  const instance = `native-browser-${Date.now()}`;
  const tool = `lookup-${instance}`;
  const body = {
    input: 'Native graph browser fixture',
    tools: [{ type: 'function', name: tool, description: 'A declaration-only fixture' }],
    client_metadata: {
      'x-codex-turn-metadata': JSON.stringify({ session_id: instance, thread_id: 'browser-thread' }),
    },
  };
  const capture = await request.post(`/api/v1/sources/cortex/instances/${instance}/reviews`, { data: {
    id: 'request', exchange_id: instance, phase: 'request', state: 'pending',
    method: 'POST', url: 'https://provider.invalid/v1/responses',
    headers: { 'User-Agent': ['codex/1.0'] },
    body_base64: Buffer.from(JSON.stringify(body)).toString('base64'),
  } });
  expect(capture.status()).toBe(201);
  let targetPage = 0;
  await expect.poll(async () => {
    let next: string | undefined = '/api/sources/cortex/entities';
    for (let number = 1; next && number <= 20; number++) {
      const result = await request.get(next);
      if (!result.ok()) return false;
      const catalogue = await result.json();
      if (catalogue.items.some((item: { display_name: string }) => item.display_name === tool)) {
        targetPage = number;
        return true;
      }
      next = catalogue.links.next;
    }
    return false;
  }).toBe(true);

  await page.goto('/ui/sources/cortex');
  const sourceNav = page.getByRole('navigation', { name: 'Source views' });
  await expect(sourceNav).toBeVisible();
  await expect(sourceNav.getByRole('link', { name: 'Native interactions', exact: true })).toHaveCount(0);
  await sourceNav.getByRole('link', { name: 'Entities', exact: true }).click();
  await expect(page).toHaveURL('/ui/sources/cortex/entities');
  const grid = page.getByRole('grid', { name: 'Entities' });
  await expect(grid).toBeVisible();
  for (const tab of ['Interactions', 'Graph', 'Diagram']) {
    await expect(page.getByRole('tab', { name: tab, exact: true })).toHaveCount(0);
  }
  for (let number = 1; number < targetPage; number++) {
    const previous = page.url();
    await page.getByRole('button', { name: 'Next page', exact: true }).click();
    await expect(page).not.toHaveURL(previous);
    await expect(grid).toBeVisible();
  }
  const toolRow = grid.getByRole('row').filter({ has: page.getByText(tool, { exact: true }) });
  await expect(toolRow.getByText('Declared only', { exact: true })).toBeVisible();
  await toolRow.click();
  await expect(page.getByRole('heading', { name: tool, exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Source evidence (1)' })).toBeVisible();
  await page.getByRole('link', { name: 'Captured item' }).click();
  await expect(page.getByRole('heading', { name: 'Captured item' })).toBeVisible();
  await expect(page.getByText('A declaration-only fixture', { exact: false }).first()).toBeVisible();
});
