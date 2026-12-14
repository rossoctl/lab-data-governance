import { afterEach, expect, it, vi } from 'vitest';
import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { LocationProbe } from '../test/LocationProbe';
import { renderWithProviders } from '../test/renderWithProviders';
import { SourcesPage } from './SourcesPage';

const source = '/api/sources/cortex';
const sessionId = 'a'.repeat(32);
const session = `${source}/sessions/${sessionId}`;
const interactions = session + '/interactions';
const detail = `${source}/interactions/reviewer`;
const timestamp = '2026-12-14T08:00:00Z';
const root = {
  id: 'root', summary: 'Opening exchange', first_observed_at: timestamp,
  caller: { id: 'agent', display_name: '/root' }, callee: { id: 'model', display_name: 'Model' },
  depth: 0, display_parent_id: null, relationship: null, links: { detail: `${source}/interactions/root` },
};
const reviewer = {
  ...root,
  id: 'reviewer', summary: 'Reviewer exchange', caller: { id: 'child', display_name: '/root/reviewer' },
  depth: 2, display_parent_id: 'spawn', relationship: 'spawned_thread', links: { detail },
};

afterEach(() => vi.unstubAllGlobals());

it('pins the Source session and keeps the native record while restarting an expired page', async () => {
  const user = userEvent.setup();
  const next = interactions + '?limit=1&cursor=next';
  let expired = false;
  const fetch = vi.fn(async (url: string) => {
    switch (url) {
      case source:
        return Response.json({ data: { id: 'cortex' }, links: {
          sessions: source + '/sessions', interactions: source + '/interactions', entities: source + '/entities',
        } });
      case source + '/sessions?limit=1':
        return Response.json({ items: [{ id: sessionId }], links: {} });
      case session:
        return Response.json({ data: { id: sessionId, reported_id: 'Bookshop' }, links: {
          self: session, source, interactions, exchanges: session + '/exchanges',
        } });
      case interactions:
        return Response.json({ items: [root], links: { next } });
      case next:
        if (expired) return Response.json({ error: { code: 'read_changed', message: 'The scoped read has changed.' } },
          { status: 409 });
        return Response.json({ items: [reviewer], links: {} }, { headers: { ETag: '"current"' } });
      case detail:
        return Response.json({ data: { id: reviewer.id, summary: reviewer.summary }, links: {}, source_facts: {
          reviewer: { caller: { ...reviewer.caller, links: {} }, target: { ...reviewer.callee, links: {} }, links: {} },
        } });
      default:
        throw new Error('Unexpected URL ' + url);
    }
  });
  vi.stubGlobal('fetch', fetch);

  renderWithProviders(<><SourcesPage /><LocationProbe /></>, { route: '/sources/cortex?native_view=interactions' });
  expect(await screen.findByRole('link', { name: 'Session Bookshop' })).toHaveAttribute('href', session.slice(4));
  expect(screen.getByTestId('location')).toHaveTextContent('session=' + sessionId);
  expect(screen.getByRole('link', { name: 'All source interactions (newest first)' })).toBeVisible();
  const first = await screen.findByRole('row', { name: /Opening exchange \/root Model/ });
  expect(first.querySelector('time')).toHaveAttribute('datetime', timestamp);
  await user.click(screen.getByRole('button', { name: 'Next page' }));
  const branch = await screen.findByRole('row', { name: /Spawned thread, depth 2.*Reviewer exchange/ });
  expect(branch.querySelector('[aria-hidden]')).toHaveTextContent('└─');
  const link = within(branch).getByRole('link', { name: 'Reviewer exchange' });
  await user.click(link);
  expect(link).toHaveAttribute('aria-current', 'true');
  expect(await screen.findByRole('region', { name: 'Native record' })).toHaveFocus();
  const selected = new URLSearchParams(screen.getByTestId('location').textContent!.split('?')[1]);
  expect(selected.get('record')).toBe(detail);
  expect(selected.get('session_interactions_page')).toBe(next);

  expired = true;
  await user.click(screen.getByRole('button', { name: 'Refresh interactions' }));
  expect(await screen.findByText('The scoped read has changed.')).toBeVisible();
  await user.click(screen.getByRole('button', { name: 'First page' }));
  expect(await screen.findByRole('link', { name: 'Opening exchange' })).toBeVisible();
  expect(screen.getByRole('region', { name: 'Native record' })).toBeVisible();
  expect(new URLSearchParams(screen.getByTestId('location').textContent!.split('?')[1]).get('record')).toBe(detail);
  const requested = fetch.mock.calls.map(([url]) => url);
  expect(requested.filter(url => url === source + '/sessions?limit=1')).toHaveLength(1);
  expect(requested).not.toContain(source + '/interactions');
  expect(requested.some(url => url.startsWith(source + '/entities'))).toBe(false);
});
