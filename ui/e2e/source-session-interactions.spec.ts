import { expect, test } from '@playwright/test';

test('inspect a returning thread and follow its exchanges and interactions', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1', 'Requires a local DG API and running capture processor.');

  const instance = `session-tree-${Date.now()}`;
  const source = '/api/sources/cortex';
  const producer = `/api/v1/sources/cortex/instances/${instance}/reviews`;
  const model = (name: string) => `${instance}-${name}`;
  const root = { thread_id: 'root', turn_id: 'opening-turn', agent_name: '/root' };
  const child = (name: string, turn: string, parentTurn = root.turn_id) => ({
    thread_id: name, turn_id: turn, agent_name: `/root/${name}`,
    parent_thread_id: root.thread_id, parent_turn_id: parentTurn,
  });
  const propose = (callId: string, name: string) => ({
    type: 'function_call', id: `item-${callId}`, call_id: callId, namespace: 'collaboration',
    name, arguments: '{}',
  });
  const report = (callId: string, name: string) => ({
    type: 'function_call_output', call_id: callId, output: JSON.stringify({ task_name: `/root/${name}` }),
  });
  const capture = async (
    exchange: string, identity: typeof root, input: unknown = 'Synthetic bookshop task',
    output?: unknown[], sessionId = instance,
  ) => {
    const metadata = { session_id: sessionId, ...identity };
    const fields = {
      exchange_id: exchange, method: 'POST', url: 'https://provider.invalid/v1/responses',
      headers: { 'User-Agent': ['codex/1.0'], 'X-Codex-Turn-Metadata': [JSON.stringify(metadata)] },
    };
    const body = (data: unknown) => Buffer.from(JSON.stringify(data)).toString('base64');
    expect((await request.post(producer, { data: {
      ...fields, id: `${exchange}-request`, phase: 'request', state: 'pending',
      body_base64: body({ model: model(exchange), input }),
    } })).status()).toBe(201);
    if (output) {
      const responseId = `${exchange}-response`;
      expect((await request.post(producer, { data: {
        ...fields, id: responseId, phase: 'response', state: 'capturing', status_code: 200,
        content_type: 'application/json',
        body_base64: body({ object: 'response', id: exchange, model: model(exchange), status: 'completed', output }),
      } })).status()).toBe(201);
      expect((await request.post(`${producer}/${responseId}/ready`, { data: {} })).status()).toBe(200);
    }
  };

  await capture('opening', root, undefined, [propose('reviewer-spawn', 'spawn_agent')]);
  await capture('reviewer-initial', child('reviewer', 'reviewer-turn'));
  await capture('second-spawn', root, [report('reviewer-spawn', 'reviewer')], [propose('calculator-spawn', 'spawn_agent')]);
  await capture('calculator-initial', child('calculator', 'calculator-turn'));
  await capture('calculator-return', root, [report('calculator-spawn', 'calculator')]);
  let session = '';
  await expect.poll(async () => {
    const sessions = await request.get(`${source}/sessions`);
    if (!sessions.ok()) return false;
    const captured = (await sessions.json()).items.find((item: { reported_id: string }) => item.reported_id === instance);
    if (!captured) return false;
    session = captured.links.self;
    return captured.counts.exchanges === 5;
  }, { timeout: 15_000 }).toBe(true);

  await page.goto('/ui/sources/cortex');
  const sessions = page.getByRole('grid', { name: 'Sessions', exact: true });
  const row = sessions.getByRole('row').filter({ has: page.getByRole('button', { name: instance, exact: true }) });
  await row.getByRole('gridcell', { name: '5 exchanges', exact: true }).dblclick();
  const threads = page.getByRole('grid', { name: 'Threads', exact: true });
  await expect(threads.locator('tbody tr')).toHaveCount(3);
  await expect(threads.getByRole('button', { name: '/root', exact: true })).toBeVisible();
  await expect(threads.getByRole('button', { name: '/root/calculator', exact: true })).toBeVisible();
  const reviewer = threads.getByRole('row').filter({
    has: page.getByRole('button', { name: '/root/reviewer', exact: true }),
  });
  const reviewerCount = reviewer.getByRole('gridcell', { name: '1 exchange', exact: true });
  const lastActivity = reviewer.locator('time');
  const originalActivity = await lastActivity.getAttribute('datetime');
  expect(originalActivity).toMatch(/^20/);
  await reviewerCount.click();
  const threadDetails = page.getByRole('complementary', { name: 'Thread details' });
  await expect(threadDetails.getByText('reviewer', { exact: true })).toBeVisible();
  await expect(threadDetails.getByText('Parent thread', { exact: true })).toBeVisible();
  await expect(threadDetails.getByText('root', { exact: true })).toBeVisible();
  const threadBookmark = page.url();

  await capture('followup', { ...root, turn_id: 'followup-turn' }, undefined, [propose('reviewer-followup', 'followup_task')]);
  await capture('reviewer-followed-up', child('reviewer', 'reviewer-new-turn', 'followup-turn'), [{
    type: 'agent_message', id: 'review-note', author: '/root/reviewer', recipient: '/root',
    content: [{ type: 'input_text', text: 'I reviewed the totals.' }],
  }]);

  await expect(reviewer.getByRole('gridcell', { name: '2 exchanges', exact: true })).toBeVisible();
  await expect(lastActivity).not.toHaveAttribute('datetime', originalActivity!);
  await expect(threads.locator('tbody tr')).toHaveCount(3);
  await expect(threadDetails.getByText('2 exchanges', { exact: true })).toBeVisible();
  await expect(threadDetails.getByText('First observed', { exact: true })).toBeVisible();
  await expect(threadDetails.getByText('Last observed', { exact: true })).toBeVisible();
  await expect(page).toHaveURL(threadBookmark);
  await page.reload();
  await expect(threadDetails.getByText('reviewer', { exact: true })).toBeVisible();

  await threadDetails.getByRole('link', { name: 'View exchanges' }).click();
  const exchanges = page.getByRole('grid', { name: 'Exchanges', exact: true });
  await expect(exchanges.getByRole('link', { name: 'reviewer-initial' })).toBeVisible();
  await expect(exchanges.getByRole('link', { name: 'reviewer-followed-up' })).toBeVisible();
  await expect(exchanges.locator('tbody tr')).toHaveCount(2);

  await page.goto('/ui/sources/cortex');
  await row.getByRole('gridcell', { name: '7 exchanges', exact: true }).click();
  await page.getByRole('link', { name: 'Open session', exact: true }).click();
  await expect(threads.locator('tbody tr')).toHaveCount(3);
  await page.getByRole('link', { name: 'Interactions', exact: true }).click();
  const table = page.getByRole('grid', { name: 'Session interactions' });
  const rows = table.locator('tbody tr');
  await expect(rows.first()).toContainText('/root');
  await expect(rows.first()).toContainText(model('opening'));
  await expect(rows.first().locator('time')).toHaveAttribute('datetime', /^20/);
  await expect(rows.nth(1)).toContainText('Spawned thread /root/reviewer');
  await expect(rows.nth(2)).toContainText(model('reviewer-initial'));
  const laterReviewer = table.getByRole('row', { name: new RegExp(`Spawned thread, depth 1.*${model('reviewer-followed-up')}`) });
  await expect(laterReviewer).toBeVisible();
  const listed = await rows.allTextContents();
  const indexOf = (value: string) => listed.findIndex(row => row.includes(value));
  expect(indexOf(model('reviewer-followed-up'))).toBeLessThan(indexOf('Spawned thread /root/calculator'));
  expect(indexOf('Spawned thread /root/calculator') + 1).toBe(indexOf(model('calculator-initial')));
  expect(indexOf(model('reviewer-followed-up'))).toBeLessThan(indexOf('followup_task'));
  await expect(table.getByRole('row', { name: /Native child, depth 2.*agent_message/ })).toBeVisible();

  // New Source activity must leave both the pinned session and its selected record alone.
  await laterReviewer.getByRole('link').click();
  const detail = page.getByRole('region', { name: 'Native record' });
  const original = detail.getByRole('link', { name: 'Original request' }).first();
  await expect(original).toBeVisible();
  await expect(detail).toBeFocused();
  const selected = page.url();
  await capture('another-session', root, undefined, undefined, instance + '-other');
  let siblingRecord = '';
  await expect.poll(async () => {
    const sessions = await request.get(`${source}/sessions?limit=100`);
    const other = (await sessions.json()).items.find((item: { reported_id: string }) => item.reported_id === instance + '-other');
    if (!other) return 0;
    const { items } = await (await request.get(other.links.interactions)).json();
    if (!items.length) return 0;
    siblingRecord = `${source}/interactions/${items[0].id}`;
    return items.length;
  }).toBe(1);
  await page.getByRole('button', { name: 'Refresh interactions' }).click();
  await expect(page).toHaveURL(selected);
  await expect(laterReviewer.getByRole('link')).toHaveAttribute('aria-current', 'true');
  await expect(original).toBeVisible();
  await page.reload();
  await expect(page).toHaveURL(selected);
  await expect(original).toBeVisible();

  await capture('session-live-update', root);
  await expect(table.getByRole('row', { name: new RegExp(model('session-live-update')) })).toBeVisible();
  await expect(page).toHaveURL(selected);

  const firstPage = await request.get(`${session}/interactions?limit=3`);
  const continuation = new URL(selected);
  continuation.searchParams.set('session_interactions_page', (await firstPage.json()).links.next);
  await page.goto(continuation.href);
  await expect(table.getByRole('row', { name: /Native child, depth 2.*agent_message/ })).toBeVisible();
  await expect(original).toBeVisible();
  await page.goBack();
  await expect(page).toHaveURL(selected);

  const siblingBookmark = new URL(selected);
  siblingBookmark.searchParams.set('record', siblingRecord);
  await page.goto(siblingBookmark.href);
  await expect(page.getByRole('heading', { name: /The requested resource is unavailable in this scope./ })).toBeVisible();
  await expect(detail).toHaveCount(0);
  await expect(original).toHaveCount(0);

  const scopedBookmark = new URL(selected);
  const interactionId = scopedBookmark.searchParams.get('record')!.split('/').at(-1)!;
  expect(scopedBookmark.searchParams.get('record')).toBe(`${session}/interactions/${interactionId}`);
  scopedBookmark.searchParams.set('record', `${source}/interactions/${interactionId}`);
  await page.goto(scopedBookmark.href);
  await expect(laterReviewer.getByRole('link')).toHaveAttribute('aria-current', 'true');
  await expect(original).toBeVisible();

  const openingId = (await firstPage.json()).items[0].id;
  const oldOpening = `${source}/interactions/${openingId}`;
  const sourceEvidence = await request.get(oldOpening + '?evidence_limit=1');
  expect(sourceEvidence.ok()).toBe(true);
  const oldPage = (await sourceEvidence.json()).links.evidence_next;
  expect(oldPage).toBeTruthy();

  const oldEvidenceBookmark = new URL(selected);
  oldEvidenceBookmark.searchParams.set('record', oldOpening);
  oldEvidenceBookmark.searchParams.set('evidence_page', oldPage);
  await page.route(
    url => url.pathname === `${session}/interactions/${openingId}` && url.searchParams.has('legacy_evidence_cursor'),
    route => route.fulfill({
      status: 503,
      json: { error: { code: 'capture_storage_unavailable', message: 'Capture storage is unavailable.' } },
    }),
    { times: 1 },
  );
  await page.goto(oldEvidenceBookmark.href);
  await expect(detail.getByRole('heading', { name: /Capture storage is unavailable\./ })).toBeVisible();
  await expect(page).toHaveURL(oldEvidenceBookmark.href);
  await detail.getByRole('button', { name: 'Retry evidence page' }).click();
  await expect(detail.getByRole('button', { name: 'First page' })).toBeVisible();
  const evidenceItems = detail.getByRole('heading', { name: /^Session evidence/ }).locator('..').getByRole('listitem');
  await expect(evidenceItems).toHaveCount(1);
  await expect.poll(() => new URL(page.url()).searchParams.get('record')).toBe(`${session}/interactions/${openingId}`);
  const canonicalEvidence = new URL(page.url()).searchParams.get('evidence_page');
  expect(canonicalEvidence).toMatch(new RegExp(`^${session}/interactions/${openingId}\\?`));
  const [before, after] = await Promise.all([request.get(oldPage), request.get(canonicalEvidence!)]);
  expect(after.ok()).toBe(true);
  const evidenceId = async (reply: typeof before) =>
    (await reply.json()).source_facts[openingId].evidence.items[0].id;
  expect(await evidenceId(after)).toBe(await evidenceId(before));
  const pageContents = await evidenceItems.first().textContent();
  await page.reload();
  await expect(evidenceItems).toHaveCount(1);
  await expect(evidenceItems).toHaveText(pageContents!);
  await page.goBack();
  await expect.poll(() => new URL(page.url()).searchParams.get('record')).toBe(`${session}/interactions/${interactionId}`);

  const foreignCursor = new URL(selected);
  const oldReviewer = `${source}/interactions/${interactionId}`;
  foreignCursor.searchParams.set('record', oldReviewer);
  foreignCursor.searchParams.set('evidence_page', oldPage.replace(oldOpening, oldReviewer));
  await page.goto(foreignCursor.href);
  await expect(page).toHaveURL(selected);
  await expect(original).toBeVisible();

  const bareBookmark = new URL(selected);
  bareBookmark.pathname = bareBookmark.pathname.slice(0, -'/interactions'.length);
  await page.goto(bareBookmark.href);
  await expect(page).toHaveURL(selected);
  await expect(original).toBeVisible();

  const legacyBookmark = new URL(selected);
  legacyBookmark.pathname = '/ui/sources/cortex';
  legacyBookmark.searchParams.set('record', `${source}/interactions/${interactionId}`);
  legacyBookmark.searchParams.set('session', session.split('/').at(-1)!);
  await page.goto(legacyBookmark.href);
  legacyBookmark.searchParams.set('record', `${session}/interactions/${interactionId}`);
  await expect(page).toHaveURL(legacyBookmark.href);
  await expect(laterReviewer.getByRole('link')).toHaveAttribute('aria-current', 'true');
  await expect(original).toBeVisible();

  await page.goto('/ui/sources/cortex/interactions');
  const catalogue = page.getByRole('grid', { name: 'Interactions', exact: true });
  await expect(catalogue).toContainText(model('another-session'));
  await expect(catalogue).toContainText('spawn_agent');
  await page.goto(selected);
  await original.click();
  await expect(page.getByRole('heading', { name: 'Exchange reviewer-followed-up' })).toBeVisible();
  await page.getByRole('link', { name: 'Session', exact: true }).click();
  await expect(page.getByRole('heading', { name: `Session ${instance}` })).toBeVisible();
  await expect(threads.locator('tbody tr')).toHaveCount(3);
});
