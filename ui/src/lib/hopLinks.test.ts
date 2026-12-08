import { describe, it, expect } from 'vitest';
import { crossedText, levelWord } from './hopLinks';

describe('levelWord', () => {
  it('says a crossing level in words, the same in every view', () => {
    expect(levelWord('value_only')).toBe('value-only');
    expect(levelWord('corroborated')).toBe('corroborated');
    expect(crossedText({ level: 'value_only', ambiguous: true })).toBe('crossed, value-only, ambiguous');
  });

  it('shows a level it does not know as the server sent it', () => {
    expect(levelWord('some_new_level')).toBe('some_new_level');
  });
});
