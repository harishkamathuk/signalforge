import { CASES } from '@/signalforge/data';
import type { ResearchDecision, ScenarioDefinition, Study } from './types';

export const SCENARIOS: ScenarioDefinition[] = [
  { id: 'reference-ohlc', label: 'Reference OHLC', profile: 'REFERENCE', path: 'OHLC' },
  { id: 'reference-olhc', label: 'Reference OLHC', profile: 'REFERENCE', path: 'OLHC' },
  { id: 'adverse-ohlc', label: 'Adverse OHLC', profile: 'ADVERSE', path: 'OHLC' },
  { id: 'adverse-olhc', label: 'Adverse OLHC', profile: 'ADVERSE', path: 'OLHC' },
];
export const STUDIES: Study[] = [
  { id: 'btc-momentum-v0', name: 'BTC Momentum v0', strategy: 'BTC Momentum', version: 'v0.0.1', instrument: 'BTC / USD', from: '2026-01-12', to: '2026-01-19', decisionCount: 24, source: 'fictional', readiness: 'ready' },
  { id: 'local-research', name: 'Local research · not connected', strategy: 'Not available', version: 'Not available', instrument: 'Not available', from: '', to: '', decisionCount: 0, source: 'authentic', readiness: 'unavailable' },
];

// Eight explicit fixture days, three existing Atlas patterns each. Repeated patterns
// are development coverage, not independent historical observations.
export const DECISIONS: ResearchDecision[] = Array.from({ length: 8 }, (_, day) =>
  CASES.map((template, index) => {
    const date = `2026-01-${String(12 + day).padStart(2, '0')}`;
    const shift = (Date.parse(`${date}T14:00:00Z`) - Date.parse('2026-01-15T14:00:00Z')) / 1000 + index * 3600;
    const candles = template.candles.map((candle) => ({ ...candle, time: candle.time + shift }));
    const decisionCandle = candles[template.decision.decisionIndex];
    if (!decisionCandle) throw new Error('Fixture decision bucket is missing');
    const timestamp = new Date(decisionCandle.time * 1000).toISOString();
    const id = day === 3 ? template.id : `D-${String(day * 3 + index + 1).padStart(3, '0')}`;
    return {
      id, studyId: 'btc-momentum-v0', timestamp, templateId: template.id,
      fixture: { ...template, candles, decision: { ...template.decision, decisionTimeUtc: `${timestamp.slice(0, 10)} ${timestamp.slice(11, 16)} UTC` } },
    };
  }),
).flat();
