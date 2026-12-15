import { screen, waitFor } from '@testing-library/react';
import { expect, vi } from 'vitest';

/**
 * Scoped rule ids the detail API serves at `GET /risk/rules/{rule_id:path}`,
 * each with the request the detail page must make for it. `riskPath`
 * encodes each `/`-separated segment, so `:` goes out as `%3A`.
 */
export const SCOPED_RULE_IDS = [
  { id: 'org/R1', api: '/risk/rules/org/R1' },
  { id: 'agent/team1:qa-bot/R1', api: '/risk/rules/agent/team1%3Aqa-bot/R1' },
] as const;

/** Stub `fetch` so `GET /risk/rules/<id>` returns a rule whose explanation names the requested id. */
export function stubRuleDetailFetch() {
  const fn = vi.fn(async (url: string) => {
    const u = String(url);
    if (u.startsWith('/risk/rules/')) {
      const id = u.slice('/risk/rules/'.length).split('/').map(decodeURIComponent).join('/');
      return {
        ok: true,
        status: 200,
        json: async () => ({
          rule_id: id,
          rule_name: null,
          categories: [],
          risk_level: 'high',
          enforcement: 'block',
          explanation: `Explanation of ${id}`,
          event_type: 'tool_call',
          data_items: [],
          data_destinations: [],
          allowed_actions: [],
          rule_sources: [],
        }),
      };
    }
    return { ok: false, status: 404, json: async () => ({ error: 'not_found', detail: u }) };
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

/** The detail page is showing rule `id`, fetched from `api`. */
export async function expectRuleDetail(fetchFn: ReturnType<typeof vi.fn>, id: string, api: string) {
  expect(await screen.findByText(`Explanation of ${id}`)).toBeInTheDocument();
  await waitFor(() => expect(fetchFn.mock.calls.map((c) => String(c[0]))).toContain(api));
}
