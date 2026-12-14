import { expect, test, type APIRequestContext } from '@playwright/test';

function captureFixture(request: APIRequestContext, instance: string) {
  return async (source: string, session: string, exchange: string, thread: string, model: string, {
    declared = [], calls = [], response = false, input = 'Inspect synthetic graph activity', metadata = {},
  }: { declared?: string[]; calls?: string[]; response?: boolean; input?: unknown; metadata?: Record<string, string> } = {}) => {
    const producer = `/api/v1/sources/${source}/instances/${instance}/reviews`;
    const fields = {
      exchange_id: exchange, method: 'POST', url: 'https://provider.invalid/v1/responses',
      headers: {
        'User-Agent': ['codex/1.0'],
        'X-Codex-Turn-Metadata': [JSON.stringify({
          session_id: session, thread_id: thread, turn_id: exchange, agent_name: '/' + thread, ...metadata,
        })],
      },
    };
    const body = (value: unknown) => Buffer.from(JSON.stringify(value)).toString('base64');
    expect((await request.post(producer, { data: {
      ...fields, id: exchange + '-request', phase: 'request', state: 'pending',
      body_base64: body({
        model, input,
        tools: declared.map(name => ({ type: 'function', name })),
      }),
    } })).status()).toBe(201);
    if (!response && !calls.length) return;
    const id = exchange + '-response';
    expect((await request.post(producer, { data: {
      ...fields, id, phase: 'response', state: 'capturing', status_code: 200, content_type: 'application/json',
      body_base64: body({ object: 'response', id: exchange, model, status: 'completed', output: [
        { type: 'message', role: 'assistant', content: [{ type: 'output_text', text: 'Graph response' }] },
        ...calls.map(name => ({
          type: 'function_call', id: 'item-' + name, call_id: 'call-' + name, name, arguments: '{}',
          ...(name === 'spawn_agent' ? { namespace: 'collaboration' } : {}),
        })),
      ] }),
    } })).status()).toBe(201);
    expect((await request.post(`${producer}/${id}/ready`, { data: {} })).status()).toBe(200);
  };
}

test('follow observed request and response arrows across the selected session’s threads', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1' || process.env.DG_NAMED_SOURCES_E2E !== '1',
    'Requires the capture worker and named Cortex sources.');
  const instance = `session-graph-${Date.now()}`;
  const capture = captureFixture(request, instance);
  const model = 'shared-' + instance;
  const offered = 'lookup-' + Date.now();
  const sibling = 'sibling-' + Date.now();
  const foreign = 'foreign-' + Date.now();
  const reviewer = 'reviewer-' + instance;
  await capture('cortex', instance, 'opening', 'root', model, { declared: [offered], response: true });
  await capture('cortex', instance, 'review', 'reviewer', reviewer);
  await capture('cortex', instance + '-sibling', 'sibling', 'root', model, { declared: [offered], calls: [offered, sibling] });
  await capture('support-staging', instance, 'opening', 'root', model, { calls: [foreign] });

  await page.goto('/ui/sources/cortex');
  const row = page.getByRole('grid', { name: 'Sessions', exact: true }).getByRole('row').filter({
    has: page.getByRole('button', { name: instance, exact: true }),
  });
  await row.dblclick();
  const tabs = page.getByRole('navigation', { name: 'Session views' });
  await expect(tabs.getByRole('link').nth(3)).toHaveText('Graph');
  await tabs.getByRole('link', { name: 'Graph', exact: true }).click();
  await expect(page.getByRole('link', { name: 'Back to sessions' })).toBeVisible();
  const graph = page.getByTestId('execution-flow-graph');
  const arrows = graph.getByRole('button', { name: /^Interaction leg/ });
  await expect(arrows).toHaveCount(3);
  const opening = graph.getByRole('button', { name: new RegExp(`request: .*\\(/root → ${model}\\)`) });
  await expect(opening).toBeVisible();
  await expect(graph.getByRole('button', { name: new RegExp(`response: .*\\(${model} → /root\\)`) })).toBeVisible();
  await expect(graph.getByRole('button', { name: new RegExp(`request: .*\\(/reviewer → ${reviewer}\\)`) })).toBeVisible();
  await expect(graph.getByText(offered, { exact: true })).toBeVisible();
  await expect(graph.getByText(sibling, { exact: true })).toHaveCount(0);
  await expect(graph.getByText(foreign, { exact: true })).toHaveCount(0);

  await opening.press('Enter');
  const evidence = page.getByRole('region', { name: 'Native record' });
  await expect(evidence.getByRole('heading', { name: 'Session evidence (3)' })).toBeVisible();
  await expect(evidence.getByRole('link', { name: 'Original request' }).first()).toBeVisible();
  await evidence.getByRole('button', { name: 'Close details' }).click();
  await page.getByRole('button', { name: 'Edges per interaction' }).click();
  await expect(arrows).toHaveCount(2);
  await page.getByRole('button', { name: 'Edges per leg' }).click();
  await expect(arrows).toHaveCount(3);

  const bookmark = page.url();
  expect(new URL(bookmark).pathname.endsWith('/graph')).toBe(true);
  await page.reload();
  await expect(tabs.getByRole('link', { name: 'Graph', exact: true })).toHaveAttribute('aria-current', 'page');
  await expect(arrows).toHaveCount(3);
  await page.getByRole('link', { name: 'Back to sessions' }).click();
  await expect(row).toBeVisible();
});

test('read across interaction pages and identify the range of a long session graph', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1' || process.env.DG_NAMED_SOURCES_E2E !== '1',
    'Requires the capture worker and named Cortex sources.');
  test.setTimeout(90_000);

  const instance = `session-graph-range-${Date.now()}`;
  const capture = captureFixture(request, instance);
  const firstModel = 'earliest-' + Date.now();
  const lastModel = 'latest-' + Date.now();
  await capture('cortex', instance, 'earliest', 'root', firstModel);
  for (let index = 0; index < 50; index += 5) {
    await Promise.all(Array.from({ length: 5 }, (_, offset) =>
      capture('cortex', instance, `middle-${index + offset}`, 'root', firstModel),
    ));
  }
  await capture('cortex', instance, 'latest', 'reviewer', lastModel);
  await page.goto('/ui/sources/cortex');
  const session = page.getByRole('grid', { name: 'Sessions', exact: true }).getByRole('row').filter({
    has: page.getByRole('button', { name: instance, exact: true }),
  });
  await session.getByRole('gridcell', { name: '52 exchanges', exact: true }).dblclick({ timeout: 30_000 });
  const tabs = page.getByRole('navigation', { name: 'Session views' });
  await tabs.getByRole('link', { name: 'Interactions', exact: true }).click();
  const table = page.getByRole('grid', { name: 'Session interactions' });
  await expect(table.getByText(lastModel, { exact: true })).toHaveCount(0);
  await page.getByRole('button', { name: 'Next page', exact: true }).click();
  await expect(table.getByText(lastModel, { exact: true })).toBeVisible();
  await tabs.getByRole('link', { name: 'Graph', exact: true }).click();

  const arrows = page.getByTestId('execution-flow-graph').getByRole('button', { name: /^Interaction leg/ });
  await expect(arrows).toHaveCount(52);
  await expect(arrows.first()).toHaveAttribute('aria-label', new RegExp(firstModel));
  await expect(arrows.last()).toHaveAttribute('aria-label', new RegExp(lastModel));

  // A dense, observed exchange takes the session beyond the graph's display range.
  const toolPrefix = 'range-' + Date.now();
  await capture('cortex', instance, 'dense', 'reviewer', lastModel, {
    calls: Array.from({ length: 150 }, (_, index) => `${toolPrefix}-${index}`),
  });
  await expect(page.getByText('Showing causal steps 1–200 of 204 observed legs.')).toBeVisible({ timeout: 30_000 });
  await expect(arrows).toHaveCount(200);
  await expect(arrows.last()).toHaveAttribute('aria-label', /^Interaction leg, step 200,/);
});

test('order a child after its verified spawn when the child was captured first', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1' || process.env.DG_NAMED_SOURCES_E2E !== '1',
    'Requires the capture worker and named Cortex sources.');
  const instance = `session-graph-spawn-${Date.now()}`;
  const capture = captureFixture(request, instance);
  const earlyModel = 'early-' + instance;
  const lateModel = 'late-' + instance;
  const rootModel = 'root-' + instance;
  const child = { agent_name: '/root/reviewer', parent_thread_id: 'root', parent_turn_id: 'opening' };
  await capture('cortex', instance, 'early', 'reviewer', earlyModel, { metadata: child });
  await capture('cortex', instance, 'opening', 'root', rootModel, { calls: ['spawn_agent'] });
  await capture('cortex', instance, 'return', 'root', rootModel, {
    metadata: { turn_id: 'opening' },
    input: [{
      type: 'function_call_output', call_id: 'call-spawn_agent',
      output: JSON.stringify({ task_name: '/root/reviewer' }),
    }],
  });
  await capture('cortex', instance, 'late', 'reviewer', lateModel, { metadata: child, response: true });
  await page.goto('/ui/sources/cortex');
  const row = page.getByRole('grid', { name: 'Sessions', exact: true }).getByRole('row').filter({
    has: page.getByRole('button', { name: instance, exact: true }),
  });
  await row.getByRole('gridcell', { name: '4 exchanges', exact: true }).dblclick();
  const tabs = page.getByRole('navigation', { name: 'Session views' });
  await tabs.getByRole('link', { name: 'Interactions', exact: true }).click();
  await expect(page.getByRole('grid', { name: 'Session interactions' }).getByText('Spawned thread /root/reviewer')).toBeVisible();
  await tabs.getByRole('link', { name: 'Graph', exact: true }).click();

  const graph = page.getByTestId('execution-flow-graph');
  const spawn = graph.getByRole('button', { name: /request: .*\(\/root → spawn_agent\)/ });
  const returned = graph.getByRole('button', { name: /response: .*\(spawn_agent → \/root\)/ });
  const early = graph.getByRole('button', { name: new RegExp(`request: .*\\(/root/reviewer → ${earlyModel}\\)`) });
  const late = graph.getByRole('button', { name: new RegExp(`request: .*\\(/root/reviewer → ${lateModel}\\)`) });
  async function causalStep(arrow: typeof spawn) {
    await expect(arrow).toBeVisible();
    return Number((await arrow.getAttribute('aria-label'))?.match(/step (\d+)/)?.[1]);
  }
  expect(await causalStep(early)).toBeGreaterThan(await causalStep(spawn));
  expect(await causalStep(late)).toBeGreaterThan(await causalStep(returned));
  const lateResponse = graph.getByRole('button', {
    name: new RegExp(`response: .*\\(${lateModel} → /root/reviewer\\)`),
  });
  expect(await causalStep(lateResponse)).toBeGreaterThan(await causalStep(late));
});
