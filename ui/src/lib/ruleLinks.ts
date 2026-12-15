/**
 * The UI route of one rule's detail page (`/risk/rules/:ruleId` in `App.tsx`).
 *
 * A rule id can be scoped (`org/R1`, `agent/team1:qa-bot/R1`): the server
 * serves those at `GET /risk/rules/{rule_id:path}`, but the UI route has ONE
 * path parameter, so a raw `/` would split the id across segments and miss
 * the route. The whole id is therefore encoded as a single segment;
 * `useParams` decodes it back, and `useRule` re-expands it into the API path.
 * Every link or navigation to a rule detail page goes through here.
 */
export function ruleDetailPath(ruleId: string): string {
  return `/risk/rules/${encodeURIComponent(ruleId)}`;
}
