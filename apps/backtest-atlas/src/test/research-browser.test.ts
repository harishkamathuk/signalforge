import { describe, expect, it } from 'vitest';
import { DECISIONS, SCENARIOS } from '@/research/fixtures';
import { duration, filterDecisions, fixtureProvider } from '@/research/provider';
import { resolveDecision, resolveScenario, resolveStudy } from '@/research/selection';
import { scenarioOutcome } from '@/research/types';

describe('fictional decision browser', () => {
  it('preserves legacy selection and normalizes invalid IDs', () => {
    expect(resolveStudy('unknown')).toBe('btc-momentum-v0');
    expect(resolveScenario({ profile: 'ADVERSE', path: 'OLHC' }).id).toBe('adverse-olhc');
    expect(resolveScenario({ scenario: 'unknown' }).id).toBe('reference-ohlc');
    expect(resolveDecision(DECISIONS, 'S02')?.id).toBe('S02');
    expect(resolveDecision([], 'S02')).toBeUndefined();
  });
  it('does not substitute fictional data for unavailable local study', async () => {
    expect(await fixtureProvider.listDecisions('btc-momentum-v0')).toHaveLength(24);
    expect(await fixtureProvider.listDecisions('local-research')).toEqual([]);
  });
  it('filters deterministically and preserves each scenario classification', () => {
    const rows = filterDecisions(DECISIONS, { query: 'S02', outcome: 'TARGET', scenario: 'reference-ohlc' });
    expect(rows.map((row) => row.id)).toEqual(['S02']);
    const decision = resolveDecision(rows, 'S02');
    if (!decision) throw new Error('S02 missing');
    expect(SCENARIOS.map((s) => scenarioOutcome(decision, s).outcomeReason)).toEqual(['TARGET', 'STOP', 'TARGET', 'STOP']);
    const f1 = DECISIONS.find((row) => row.id === 'F1');
    const s01 = DECISIONS.find((row) => row.id === 'S01');
    const adverse = SCENARIOS.find((s) => s.id === 'adverse-ohlc');
    const reference = SCENARIOS.find((s) => s.id === 'reference-ohlc');
    if (!f1 || !s01 || !adverse || !reference) throw new Error('Fixture missing');
    expect(duration(f1, adverse).kind).toBe('not-applicable');
    expect(duration(s01, reference).kind).toBe('unavailable');
    expect(filterDecisions(DECISIONS, { query: 'no-such-decision' })).toEqual([]);
  });
});
