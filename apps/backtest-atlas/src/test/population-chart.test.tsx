import { readFileSync } from 'node:fs';
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import fixture from '../../../../tests/fixtures/sf367/chart-v1.json';
import { agrees, chartPacket } from '@/research/chart-contract';
import type { Decision } from '@/research/connected-contract';
import { ConnectedChart } from '@/components/workstation/ConnectedChart';

vi.mock('lightweight-charts', () => ({ createChart: () => { throw new Error('no canvas in fixture'); } }));

const assurance = {
  contract: 'sf367-population-v1', adoption: 'PROPOSED', verification: 'FICTIONAL_INTEGRATED_REVIEW_ONLY',
  oos_economic_consistency: 'NOT_VERIFIED', full_window_r_reconciliation: 'NOT_VERIFIED',
  oos: 'SEALED', execution_valid: false,
};
function packet() {
  const data = chartPacket.parse(structuredClone(fixture));
  const chart = data.chart;
  if (chart.status !== 'AVAILABLE') throw new Error('Expected an available fictional chart fixture');
  chart.view.candles.pop(); // expiry is an exclusive boundary at 00:10
  return { ...data, chart, schema: 'sf-research-chart-population-v1', assurance };
}

describe('fictional population assurance and context', () => {
  it('admits exclusive expiry and preserves the representative decoder', () => {
    const data = packet();
    expect(chartPacket.safeParse(data).success).toBe(true);
    expect(chartPacket.safeParse({ ...data, schema: 'sf-research-chart-v1', assurance: undefined }).success).toBe(false);
    expect(chartPacket.safeParse({ ...data, data_mode: 'AUTHENTIC' }).success).toBe(false);
    expect(chartPacket.safeParse({ ...data, assurance: { ...assurance, adoption: 'ACCEPTED' } }).success).toBe(false);
  });
  it('keeps early terminal candles without covering future metadata', () => {
    const data = packet();
    const blocked = data.chart.view.lanes.ADVERSE_RAW.BTC_OLHC_PATH_V1;
    data.chart.view.lanes.ADVERSE_RAW.BTC_OHLC_PATH_V1 = blocked;
    data.chart.view.candles = data.chart.view.candles.slice(0, 8);
    expect(chartPacket.safeParse(data).success).toBe(true);
    data.chart.view.candles.pop(); // omit terminal opening bucket
    expect(chartPacket.safeParse(data).success).toBe(false);
  });
  it('rejects gaps, padded contexts, unknown assurance and wrong masks', () => {
    const data = packet();
    const gap = structuredClone(data);
    gap.chart.view.candles.splice(3, 1);
    expect(chartPacket.safeParse(gap).success).toBe(false);
    expect(chartPacket.safeParse({ ...fixture, schema: data.schema, assurance }).success).toBe(false);
    expect(chartPacket.safeParse({ ...data, assurance: { ...assurance, extra: true } }).success).toBe(false);
  });
  it('validates the actual disposable PostgreSQL API packet when provided', () => {
    const file = process.env['SF367_POPULATION_PACKET'];
    const data: unknown = file ? JSON.parse(readFileSync(file, 'utf8')) : packet();
    const parsed = chartPacket.parse(data);
    expect(parsed.data_mode).toBe('FICTIONAL');
    expect(parsed.schema).toBe('sf-research-chart-population-v1');
    render(<ConnectedChart chart={parsed.chart} />);
    if (parsed.chart.status === 'AVAILABLE') expect(screen.getByText('Saved decision context')).toBeDefined();
  });
  it('permits registered context-unsupported dispositions without changing legacy agreement', () => {
    const decision: Decision = {
      decision_id: fixture.decision_id, decision_end_utc: fixture.decision_id, scenarios: [],
    };
    const unavailable = { status: 'UNAVAILABLE', reason_code: 'UNSUPPORTED' } as const;
    expect(agrees(unavailable, decision, true)).toBe(true);
    expect(agrees(unavailable, decision)).toBe(false);
  });
});

describe('proposed authentic population packet', () => {
  const authenticAssurance = {
    ...assurance, contract: 'sf367-authentic-population-v1',
    verification: 'AUTHENTIC_POPULATION_NOT_VERIFIED',
  };
  it('accepts only the exact proposed authentic mode and assurance', () => {
    const fictional = packet();
    const authentic = {
      ...fictional, data_mode: 'AUTHENTIC', assurance: authenticAssurance,
    };
    const parsed = chartPacket.parse(authentic);
    expect(parsed.data_mode).toBe('AUTHENTIC');
    expect(chartPacket.safeParse({ ...authentic, assurance }).success).toBe(false);
    expect(chartPacket.safeParse({ ...authentic, data_mode: 'FICTIONAL' }).success).toBe(false);
    expect(chartPacket.safeParse({ ...authentic, assurance: {
      ...authenticAssurance, adoption: 'ACCEPTED',
    } }).success).toBe(false);
    expect(chartPacket.safeParse({ ...authentic, assurance: {
      ...authenticAssurance, execution_valid: true,
    } }).success).toBe(false);
    expect(chartPacket.safeParse({ ...authentic, schema: 'sf-research-chart-v1' }).success).toBe(false);
    render(<ConnectedChart chart={parsed.chart} />);
    expect(screen.getByText('Saved decision context')).toBeDefined();
  });
});
