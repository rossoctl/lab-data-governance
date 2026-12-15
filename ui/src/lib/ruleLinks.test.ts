import { describe, it, expect } from 'vitest';
import { ruleDetailPath } from './ruleLinks';

describe('ruleDetailPath', () => {
  it('leaves a plain rule id readable', () => {
    expect(ruleDetailPath('DG-001')).toBe('/risk/rules/DG-001');
  });

  // The route has one `:ruleId` param; the round trip through the router is
  // covered by the cards' and the decision panel's scoped-link tests.
  it('encodes a scoped id as one path segment', () => {
    expect(ruleDetailPath('org/R1')).toBe('/risk/rules/org%2FR1');
    expect(ruleDetailPath('agent/team1:qa-bot/R1')).toBe('/risk/rules/agent%2Fteam1%3Aqa-bot%2FR1');
  });
});
