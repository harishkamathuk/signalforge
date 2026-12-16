import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { canonicalDecision, decode, parseTarget } from '@/research/connected-contract';

const bytes = readFileSync(resolve('../../tests/fixtures/sf366/decision-v1.json'));
const fixture: unknown = JSON.parse(bytes.toString('utf8'));
const detailPath = '/v1/studies/fixture-study/decisions/2025-10-31T00:05:00+00:00';

function target(value: string) {
  const parsed = parseTarget(value);
  if (!parsed) throw new Error('Invalid test target');
  return parsed;
}
function detail() {
  const parsed = decode(target(detailPath), fixture);
  if (parsed?.kind !== 'detail') throw new Error('Invalid fixture');
  return parsed.value;
}

describe('accepted SF366 categorical wire', () => {
  it('pins the shared PR375 blob and preserves its exact identity', () => {
    const hash = createHash('sha1').update('blob ' + String(bytes.length) + '\0').update(bytes).digest('hex');
    expect(hash).toBe('3feb0c66596478c5b345f709b6b3b47b45a17fb3');
    expect(detail().decision.decision_id).toBe('2025-10-31T00:05:00+00:00');
    expect(detail().decision.scenarios.map(s => s.category)).toEqual(['TARGET', 'TARGET', 'STOP', 'STOP']);
  });
  it('rejects authentic, extra, wrong identity, duplicate lane, bad membership and split outcomes', () => {
    const d = detail();
    expect(decode(target(detailPath), { ...d, data_mode: 'AUTHENTIC' })).toBeNull();
    expect(decode(target(detailPath), { ...d, price: 100 })).toBeNull();
    expect(decode(target(detailPath.replace('00:05', '00:10')), d)).toBeNull();
    const first = d.decision.scenarios[0];
    if (!first) throw new Error('Missing lane');
    expect(decode(target(detailPath), { ...d, decision: { ...d.decision, scenarios: [first, first, first, first] } })).toBeNull();
    expect(decode(target(detailPath), { ...d, decision: { ...d.decision, scenarios: [{ ...first, membership: 'BLOCKED' }, ...d.decision.scenarios.slice(1)] } })).toBeNull();
    const split = '2026-07-01T00:00:00+00:00';
    expect(decode(target('/v1/studies/fixture-study/decisions/' + split), {
      ...d, decision: { ...d.decision, decision_id: split, decision_end_utc: split },
    })).toBeNull();
  });
  it('preserves unsupported as a distinct created category, never a completed result', () => {
    const d = detail();
    const candidate = {
      ...d, decision: { ...d.decision, scenarios: d.decision.scenarios.map((s, i) =>
        i === 0 ? { ...s, category: 'UNSUPPORTED' } : s) },
    };
    const decoded = decode(target(detailPath), candidate);
    expect(decoded?.kind).toBe('detail');
    if (decoded?.kind !== 'detail') throw new Error('Unsupported detail denied');
    expect(decoded.value.decision.scenarios[0]?.category).toBe('UNSUPPORTED');
    expect(decoded.value.decision.scenarios[0]?.membership).toBe('CREATED');
  });
  it('keeps literal detail identity and encodes query plus; rejects unapproved operations', () => {
    expect(canonicalDecision('2025-10-31T00:05:00Z')).toBe(false);
    expect(canonicalDecision('2025-10-31T00:06:00+00:00')).toBe(false);
    expect(canonicalDecision('2026-07-01T00:05:00+00:00')).toBe(false);
    expect(parseTarget(detailPath.replaceAll('+', '%2B'))).toBeNull();
    expect(parseTarget('/v1/view')).toBeNull();
    expect(parseTarget('/v1/studies/fixture-study/decisions?search=00%2B00')).not.toBeNull();
    expect(parseTarget('/v1/studies/fixture-study/decisions?search=00+00')).toBeNull();
    expect(parseTarget('/v1/studies/fixture-study/decisions?limit=1&limit=2')).toBeNull();
    expect(parseTarget('/v1/studies/fixture-study/decisions?offset=1')).toBeNull();
    expect(parseTarget('/v1/studies/fixture-study/decisions?sort=r')).toBeNull();
  });
});
