import { expect, test } from '@playwright/test';

test('read two spawned threads in observation order and follow their evidence', async ({ page, request }) => {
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
  await capture('followup', { ...root, turn_id: 'followup-turn' }, undefined, [propose('reviewer-followup', 'followup_task')]);
  await capture('reviewer-followed-up', child('reviewer', 'reviewer-new-turn', 'followup-turn'), [{
    type: 'agent_message', id: 'review-note', author: '/root/reviewer', recipient: '/root',
    content: [{ type: 'input_text', text: 'I reviewed the totals.' }],
  }]);

  let session = '';
  await expect.poll(async () => {
    const sessions = await request.get(`${source}/sessions`);
    if (!sessions.ok()) return false;
    session = (await sessions.json()).items.find((item: { reported_id: string }) => item.reported_id === instance)?.links.self;
    if (!session) return false;
    const read = await request.get(`${session}/interactions`);
    if (!read.ok()) return false;
    const { items } = await read.json();
    return items.length === 12 && items.some((item: { spawned_agent_name?: string }) => item.spawned_agent_name === '/root/reviewer');
  }, { timeout: 15_000 }).toBe(true);

  // Include this test alongside suites that insert other Source sessions.
  await page.goto(`/ui/sources/cortex?session=${session.split('/').at(-1)}`);
  await expect(page.getByRole('link', { name: `Session ${instance}` })).toBeVisible();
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
  await expect.poll(async () => {
    const sessions = await request.get(`${source}/sessions?limit=100`);
    const other = (await sessions.json()).items.find((item: { reported_id: string }) => item.reported_id === instance + '-other');
    if (!other) return 0;
    return (await (await request.get(other.links.interactions)).json()).items.length;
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

  await page.getByRole('link', { name: 'All source interactions (newest first)' }).click();
  const catalogue = page.getByRole('grid', { name: 'Interactions', exact: true });
  await expect(catalogue).toContainText(model('another-session'));
  await expect(catalogue).toContainText('spawn_agent');
  await page.goBack();
  await expect(table).toBeVisible();
  await original.click();
  await expect(page.getByRole('heading', { name: 'Exchange reviewer-followed-up' })).toBeVisible();
  await page.getByRole('link', { name: 'Session', exact: true }).click();
  await expect(page.getByRole('heading', { name: `Session ${instance}` })).toBeVisible();
  await expect(table.locator('tbody tr').first()).toContainText(model('opening'));
  await expect(page.getByRole('grid', { name: 'Exchanges', exact: true })).toContainText('reviewer-followed-up');
});
