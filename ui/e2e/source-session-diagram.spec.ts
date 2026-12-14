import { expect, test, type Locator } from '@playwright/test';
import { captureFixture } from './fixtures/session-capture';

async function lifelineX(lifelines: Locator, label: string) {
  const head = lifelines.getByText(label, { exact: true });
  await expect(head).toBeVisible();
  const x = await head.getAttribute('x');
  expect(x).toBeTruthy();
  return x!;
}

test('reopen a session diagram and follow its causal arrows across threads', async ({ page, request, browser }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1' || process.env.DG_NAMED_SOURCES_E2E !== '1',
    'Requires the capture worker and named Cortex sources.');
  const suffix = Date.now().toString(36);
  const session = 'diagram-' + suffix;
  const capture = captureFixture(request, session);
  const model = 'shared-' + suffix;
  const childModel = 'review-' + suffix;
  const offered = 'lookup-' + suffix;
  const unrelatedTool = 'unrelated-' + suffix;
  await capture('cortex', session, 'review', 'reviewer', childModel, {
    response: true,
    metadata: { agent_name: '/root/reviewer', parent_thread_id: 'root', parent_turn_id: 'opening' },
  });
  await capture('cortex', session, 'opening', 'root', model, { declared: [offered], calls: ['spawn_agent'] });
  await capture('cortex', session, 'return', 'root', model, {
    metadata: { turn_id: 'opening' },
    input: [{
      type: 'function_call_output', call_id: 'call-spawn_agent',
      output: JSON.stringify({ task_name: '/root/reviewer' }),
    }],
  });
  await capture('cortex', session + '-unrelated', 'unrelated', 'other-root', model, {
    declared: [offered], calls: [offered, unrelatedTool],
  });

  await page.goto('/ui/sources/cortex');
  const grid = page.getByRole('grid', { name: 'Sessions', exact: true });
  const sessionRow = grid.getByRole('row').filter({
    has: page.getByRole('button', { name: session, exact: true }),
  });
  await expect(grid.getByRole('button', { name: session + '-unrelated', exact: true })).toBeVisible();
  await sessionRow.getByRole('gridcell', { name: '3 exchanges', exact: true }).dblclick();
  const tabs = page.getByRole('navigation', { name: 'Session views' });
  await expect(tabs.getByRole('link')).toHaveText(['Threads', 'Entities', 'Interactions', 'Graph', 'Diagram']);
  await tabs.getByRole('link', { name: 'Diagram' }).click();
  const diagram = page.getByTestId('interaction-diagram');
  const lifelines = diagram.getByTestId('dg-seq-lifeline');
  await expect(lifelines).toHaveCount(5);
  for (const label of ['/root', model, 'spawn_agent', '/root/reviewer', childModel]) {
    await expect(lifelines.getByText(label, { exact: true })).toBeVisible();
  }
  await expect(lifelines.getByText(offered, { exact: true })).toHaveCount(0);
  await expect(lifelines.getByText(unrelatedTool, { exact: true })).toHaveCount(0);

  const arrows = diagram.getByRole('button', { name: /^Step / });
  await expect(arrows).toHaveCount(7);
  const rootX = await lifelineX(lifelines, '/root');
  const spawnX = await lifelineX(lifelines, 'spawn_agent');
  const reviewerX = await lifelineX(lifelines, '/root/reviewer');
  const modelX = await lifelineX(lifelines, childModel);
  const arrowBetween = (from: string, to: string) => arrows.filter({
    has: page.locator(`line[x1="${from}"][x2="${to}"]`),
  });
  const spawn = arrowBetween(rootX, spawnX);
  const childRequest = arrowBetween(reviewerX, modelX);
  const childResponse = arrowBetween(modelX, reviewerX);
  await expect(spawn).toHaveAccessibleName(/request: Tool proposal/);
  await expect(childRequest).toHaveAccessibleName(/request: LLM exchange/);
  await expect(childResponse).toHaveAccessibleName(/response: LLM exchange/);
  const parentStep = Number(await spawn.getAttribute('data-step'));
  const requestStep = Number(await childRequest.getAttribute('data-step'));
  const responseStep = Number(await childResponse.getAttribute('data-step'));
  expect(requestStep).toBeGreaterThan(parentStep);
  expect(responseStep).toBeGreaterThan(requestStep);
  expect(Number(await childRequest.getAttribute('data-seq'))).toBeLessThan(Number(await spawn.getAttribute('data-seq')));

  expect(reviewerX).not.toBe(modelX);
  for (const [arrow, to] of [[childRequest, modelX], [childResponse, reviewerX]] as const) {
    const tip = (await arrow.locator('polygon').getAttribute('points'))?.split(' ')[0];
    expect(tip?.split(',')[0]).toBe(to);
  }
  await expect(childResponse.locator('line')).toHaveAttribute('stroke-dasharray', '4 3');

  await childRequest.press('Enter');
  const evidence = page.getByRole('region', { name: 'Native record' });
  await expect(evidence.getByRole('link', { name: 'Original request' }).first()).toBeVisible();
  const bookmark = page.url();
  expect(new URL(bookmark).pathname.endsWith('/diagram')).toBe(true);
  await page.getByRole('link', { name: 'Back to sessions' }).click();
  await expect(sessionRow).toHaveAttribute('aria-selected', 'true');

  const fresh = await browser.newPage();
  try {
    await fresh.goto(bookmark);
    await expect(fresh.getByRole('link', { name: 'Diagram', exact: true })).toHaveAttribute('aria-current', 'page');
    await expect(fresh.getByTestId('interaction-diagram').getByRole('button', { name: /^Step / })).toHaveCount(7);
    await expect(fresh.getByRole('region', { name: 'Native record' }).getByRole('link', { name: 'Original request' }).first()).toBeVisible();
    await fresh.getByRole('link', { name: 'Back to sessions' }).click();
    await expect(fresh.getByRole('grid', { name: 'Sessions', exact: true }).getByRole('button', { name: session, exact: true })).toBeVisible();
  } finally {
    await fresh.close();
  }
});

test('draw arrows across interaction pages and identify the displayed range', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1' || process.env.DG_NAMED_SOURCES_E2E !== '1',
    'Requires the capture worker and named Cortex sources.');
  test.setTimeout(90_000);
  const suffix = Date.now().toString(36);
  const session = 'diagram-range-' + suffix;
  const capture = captureFixture(request, session);
  const firstModel = 'first-' + suffix;
  const lastModel = 'last-' + suffix;
  await capture('cortex', session, 'first', 'root', firstModel);
  for (let index = 0; index < 50; index += 5) {
    await Promise.all(Array.from({ length: 5 }, (_, offset) =>
      capture('cortex', session, `middle-${index + offset}`, 'root', firstModel),
    ));
  }
  await capture('cortex', session, 'last', 'reviewer', lastModel);

  await page.goto('/ui/sources/cortex');
  const sessionRow = page.getByRole('grid', { name: 'Sessions', exact: true }).getByRole('row').filter({
    has: page.getByRole('button', { name: session, exact: true }),
  });
  await sessionRow.getByRole('gridcell', { name: '52 exchanges', exact: true }).dblclick({ timeout: 30_000 });
  const tabs = page.getByRole('navigation', { name: 'Session views' });
  await tabs.getByRole('link', { name: 'Interactions', exact: true }).click();
  const table = page.getByRole('grid', { name: 'Session interactions' });
  await expect(table.getByText(firstModel, { exact: true }).first()).toBeVisible();
  await expect(table.getByText(lastModel, { exact: true })).toHaveCount(0);
  await page.getByRole('button', { name: 'Next page', exact: true }).click();
  await expect(table.getByText(lastModel, { exact: true })).toBeVisible();
  await tabs.getByRole('link', { name: 'Diagram', exact: true }).click();

  const diagram = page.getByTestId('interaction-diagram');
  const lifelines = diagram.getByTestId('dg-seq-lifeline');
  const arrows = diagram.getByRole('button', { name: /^Step / });
  await expect(arrows).toHaveCount(52);
  await expect(arrows.first().locator('line')).toHaveAttribute('x2', await lifelineX(lifelines, firstModel));
  await expect(arrows.last().locator('line')).toHaveAttribute('x2', await lifelineX(lifelines, lastModel));

  // Keep the diagram open while enough calls arrive to exceed its causal range.
  await capture('cortex', session, 'dense', 'reviewer', lastModel, {
    calls: Array.from({ length: 150 }, (_, index) => `diagram-${suffix}-${index}`),
  });
  await expect(page.getByText('Showing causal steps 1–200 of 204 observed legs.')).toBeVisible({ timeout: 30_000 });
  await expect(arrows).toHaveCount(200);
  await expect(arrows.last()).toHaveAccessibleName(/^Step 200,/);
  await page.reload();
  await expect(tabs.getByRole('link', { name: 'Diagram', exact: true })).toHaveAttribute('aria-current', 'page');
  await expect(page.getByText('Showing causal steps 1–200 of 204 observed legs.')).toBeVisible();
  await expect(arrows).toHaveCount(200);
});

test('use unique reported parent turns and ignore ambiguous or cyclic claims in Diagram', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1', 'Requires a local DG API and running capture processor.');
  const session = 'diagram-parent-' + Date.now().toString(36);
  const capture = captureFixture(request, session);
  const claims = (thread: string, turn: string) => ({ parent_thread_id: thread, parent_turn_id: turn });

  await capture('cortex', session, 'child', 'child', 'unique-child', { metadata: claims('root', 'opening') });
  await capture('cortex', session, 'opening', 'root', 'unique-parent');
  await capture('cortex', session, 'ambiguous-child', 'ambiguous-child', 'ambiguous-child-model', {
    metadata: claims('ambiguous-root', 'shared-turn'),
  });
  await capture('cortex', session, 'first-possible', 'ambiguous-root', 'possible-parent-one', {
    metadata: { turn_id: 'shared-turn' },
  });
  await capture('cortex', session, 'second-possible', 'ambiguous-root', 'possible-parent-two', {
    metadata: { turn_id: 'shared-turn' },
  });
  await capture('cortex', session, 'cycle-a', 'cycle-a', 'cycle-model-a', { metadata: claims('cycle-b', 'cycle-b') });
  await capture('cortex', session, 'cycle-b', 'cycle-b', 'cycle-model-b', { metadata: claims('cycle-a', 'cycle-a') });
  await capture('cortex', session + '-sibling', 'foreign-turn', 'root', 'sibling-parent', {
    metadata: { turn_id: 'opening' },
  });

  await page.goto('/ui/sources/cortex');
  const row = page.getByRole('grid', { name: 'Sessions', exact: true }).getByRole('row').filter({
    has: page.getByRole('button', { name: session, exact: true }),
  });
  await row.getByRole('gridcell', { name: '7 exchanges', exact: true }).dblclick();
  await page.getByRole('link', { name: 'Diagram', exact: true }).click();
  const diagram = page.getByTestId('interaction-diagram');
  const arrows = diagram.getByRole('button', { name: /^Step / });
  const lifelines = diagram.getByTestId('dg-seq-lifeline');
  await expect(arrows).toHaveCount(7);
  async function stepTo(model: string) {
    const x = await lifelineX(lifelines, model);
    return Number(await arrows.filter({ has: page.locator(`line[x2="${x}"]`) }).getAttribute('data-step'));
  }
  expect(await stepTo('unique-parent')).toBeLessThan(await stepTo('unique-child'));
  expect(await stepTo('ambiguous-child-model')).toBeLessThan(await stepTo('possible-parent-one'));
  expect(await stepTo('ambiguous-child-model')).toBeLessThan(await stepTo('possible-parent-two'));
  expect(await stepTo('cycle-model-a')).toBeLessThan(await stepTo('cycle-model-b'));
  await expect(lifelines.getByText('sibling-parent', { exact: true })).toHaveCount(0);
});
