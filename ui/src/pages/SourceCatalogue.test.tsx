import { afterEach, expect, it, vi } from 'vitest';
import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useNavigate } from 'react-router-dom';

import { LocationProbe } from '../test/LocationProbe';
import { renderWithProviders } from '../test/renderWithProviders';
import { SourcesPage } from './SourcesPage';

const sources = '/api/sources';
const cortex = sources + '/cortex';
const sessions = cortex + '/sessions';
const sessionId = 'a'.repeat(32);
const session = sessions + '/' + sessionId;
const firstObserved = '2026-12-14T08:00:00Z';
const lastObserved = '2026-12-14T09:00:00Z';
const secondPage = sources + '?cursor=second';
const bookshop = {
  id: 'cortex', display_name: 'Bookshop pilot', source_type: 'cortex',
  first_observed_at: firstObserved, last_observed_at: lastObserved, counts: { sessions: 1 },
  links: { self: cortex, sessions, interactions: cortex + '/interactions',
    entities: cortex + '/entities', diagnostics: cortex + '/diagnostics' },
};
const support = {
  ...bookshop, id: 'support-staging', display_name: 'Support staging', counts: { sessions: 0 },
  links: { self: sources + '/support-staging' },
};
const opening = {
  id: sessionId, reported_id: 'bookshop-session', counts: { threads: 1, exchanges: 2 },
  first_observed_at: firstObserved, last_observed_at: lastObserved,
  links: { self: session, source: cortex, interactions: session + '/interactions' },
};

function mockCatalogue() {
  const fetch = vi.fn(async (url: string) => {
    switch (url) {
      case sources: return Response.json({ items: [bookshop, support], links: { next: secondPage } });
      case secondPage: return Response.json({ items: [], links: {} });
      case cortex: return Response.json({ data: { ...bookshop, harness: {
        state: 'single', name: 'Codex', version: '1.0', claims: { items: [], count: 0 },
      } }, links: bookshop.links });
      case sessions: return Response.json({ items: [opening], links: {} });
      case session: return Response.json({ data: opening, links: opening.links });
      case session + '/interactions': return Response.json({ items: [], links: {} });
      default: return Response.json({ error: { message: 'The requested resource is unavailable in this scope.' } },
        { status: 404 });
    }
  });
  vi.stubGlobal('fetch', fetch);
  return fetch;
}

function BackButton() {
  const navigate = useNavigate();
  return <button type="button" onClick={() => navigate(-1)}>Back</button>;
}

function location() {
  return screen.getByTestId('location').textContent;
}

afterEach(() => vi.unstubAllGlobals());

it('selects Source and Session rows without navigating, and keeps their selections on Back', async () => {
  mockCatalogue();
  const user = userEvent.setup();
  renderWithProviders(<><SourcesPage /><BackButton /><LocationProbe /></>, { route: '/sources' });
  const source = await screen.findByRole('row', { name: /Bookshop pilot/ });
  const name = within(source).getByRole('button', { name: 'Bookshop pilot' });
  expect(within(source).getByText('1 session')).toBeVisible();
  expect(within(source).getByText('Cortex')).toBeVisible();
  expect(screen.getByText('0 sessions')).toBeVisible();

  await user.click(within(source).getByText('1 session'));
  expect(location()).toBe('/sources?selected=cortex');
  expect(source).toHaveAttribute('aria-selected', 'true');
  const sourcePanel = screen.getByRole('complementary', { name: 'Source details' });
  expect(await within(sourcePanel).findByText('Codex 1.0')).toBeVisible();
  expect(within(sourcePanel).getByText('Cortex')).toBeVisible();
  expect(within(sourcePanel).getByText('cortex')).toBeVisible();
  expect(within(sourcePanel).getByRole('link', { name: 'Open source' })).toHaveAttribute('href', '/sources/cortex/sessions');

  await user.click(within(sourcePanel).getByRole('button', { name: 'Close details' }));
  expect(name).toHaveFocus();
  expect(location()).toBe('/sources');
  await user.dblClick(within(source).getByText('1 session'));
  const sessionTable = await screen.findByRole('grid', { name: 'Sessions' });
  expect(location()).toBe('/sources/cortex/sessions');
  expect(screen.getByRole('heading', { name: 'Bookshop pilot' })).toHaveFocus();
  expect(screen.queryByRole('link', { name: 'Native interactions' })).not.toBeInTheDocument();

  const sessionName = within(sessionTable).getByRole('button', { name: opening.reported_id });
  sessionName.focus();
  await user.keyboard('{Enter}');
  const sessionPanel = screen.getByRole('complementary', { name: 'Session details' });
  expect(sessionPanel).toHaveFocus();
  expect(location()).toBe('/sources/cortex/sessions?selected=' + sessionId);
  expect(await within(sessionPanel).findByText('2 exchanges')).toBeVisible();
  expect(sessionPanel.querySelector('time')).toHaveAttribute('datetime', firstObserved);
  await user.click(within(sessionPanel).getByRole('link', { name: 'Open session' }));
  expect(await screen.findByRole('heading', { name: 'Session ' + opening.reported_id })).toHaveFocus();
  expect(location()).toBe('/sources/cortex/sessions/' + sessionId + '/threads');

  await user.click(screen.getByRole('button', { name: 'Back' }));
  expect(await screen.findByRole('link', { name: 'Open session' })).toBeVisible();
  await user.click(screen.getByRole('button', { name: 'Back' }));
  expect(await screen.findByRole('grid', { name: 'Sessions' })).toBeVisible();
  await user.click(screen.getByRole('button', { name: 'Back' }));
  expect(await screen.findByRole('link', { name: 'Open source' })).toBeVisible();
  expect(location()).toBe('/sources?selected=cortex');
});

it('reopens a bookmarked Source on another catalogue page and keeps its page when closed', async () => {
  mockCatalogue();
  const user = userEvent.setup();
  const route = '/sources?' + new URLSearchParams({ catalogue_page: secondPage, selected: bookshop.id });
  renderWithProviders(<><SourcesPage /><LocationProbe /></>, { route });
  expect(await screen.findByText('No sources observed.')).toBeVisible();
  expect(await screen.findByRole('link', { name: 'Open source' })).toBeVisible();
  expect(screen.queryByRole('row', { selected: true })).not.toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'Close details' }));
  expect(location()).toBe('/sources?' + new URLSearchParams({ catalogue_page: secondPage }));
  expect(screen.queryByRole('complementary')).not.toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'First page' }));
  expect(await screen.findByRole('grid', { name: 'Sources' })).toBeVisible();
});

it('shows an unavailable Session for a valid selection missing from the scoped read', async () => {
  const fetch = mockCatalogue();
  const missing = 'b'.repeat(32);
  const route = '/sources/cortex/sessions?selected=' + missing;
  renderWithProviders(<><SourcesPage /><LocationProbe /></>, { route });
  expect(await screen.findByRole('grid', { name: 'Sessions' })).toBeVisible();
  const panel = screen.getByRole('complementary', { name: 'Session details' });
  expect(await within(panel).findByText('Selected session is unavailable.')).toBeVisible();
  expect(within(panel).queryByRole('link', { name: 'Open session' })).not.toBeInTheDocument();
  expect(fetch.mock.calls.map(([url]) => url)).toContain(sessions + '/' + missing);
  expect(location()).toBe(route);
});

it('reads a pinned legacy session when its source ID is entities', async () => {
  const sourceUrl = sources + '/entities';
  const pin = sourceUrl + '/sessions/' + sessionId;
  const sourceLinks = {
    sessions: sourceUrl + '/sessions', interactions: sourceUrl + '/interactions', entities: sourceUrl + '/entities',
  };
  const fetch = vi.fn(async (url: string) => {
    switch (url) {
      case sourceUrl: return Response.json({ data: { ...bookshop, id: 'entities' }, links: sourceLinks });
      case pin: return Response.json({ data: opening, links: { self: pin, interactions: pin + '/interactions' } });
      case pin + '/interactions': return Response.json({ items: [], links: {} });
      default: throw new Error('Unexpected URL ' + url);
    }
  });
  vi.stubGlobal('fetch', fetch);
  renderWithProviders(<SourcesPage />, { route: '/sources/entities?session=' + sessionId });
  expect(await screen.findByText('No interactions observed in this session.')).toBeVisible();
  expect(screen.getByRole('tab', { name: 'Interactions', selected: true })).toBeVisible();
  expect(fetch.mock.calls.map(([url]) => url)).not.toContain(sourceLinks.entities);
});

it('opens the canonical detail path for a source named request', async () => {
  const sourceUrl = sources + '/request';
  const requestSource = { ...bookshop, id: 'request', links: { self: sourceUrl, sessions: sourceUrl + '/sessions' } };
  const fetch = vi.fn(async (url: string) => {
    if (url === sources) return Response.json({ items: [requestSource], links: {} });
    if (url === sourceUrl) return Response.json({ data: requestSource, links: requestSource.links });
    throw new Error('Unexpected URL ' + url);
  });
  vi.stubGlobal('fetch', fetch);
  renderWithProviders(<SourcesPage />, { route: '/sources?selected=request' });
  expect(await screen.findByRole('link', { name: 'Open source' })).toHaveAttribute('href', '/sources/request/sessions');
});
