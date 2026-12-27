import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import fixture from '../../../../tests/fixtures/sf367/chart-v1.json';
import { ConnectedChart } from '@/components/workstation/ConnectedChart';
import { chartPacket, type Chart } from '@/research/chart-contract';
import {
  APPROVED_STRATEGY_ID,
  APPROVED_STRATEGY_VERSION,
  type StudyProvenance,
} from '@/research/strategy-candles';

const chartHarness = vi.hoisted(() => {
  const addSeries = vi.fn(() => ({
    setData: vi.fn(),
    createPriceLine: vi.fn(),
  }));
  const fitContent = vi.fn();
  const getVisibleRange = vi.fn<() => { from: number; to: number } | null>(() => null);
  const setVisibleRange = vi.fn();
  const setVisibleLogicalRange = vi.fn();
  const applyOptions = vi.fn();
  const remove = vi.fn();
  const makeChart = () => ({
    addSeries,
    panes: vi.fn(() => [{}, { setHeight: vi.fn() }]),
    timeScale: vi.fn(() => ({
      fitContent,
      getVisibleRange,
      setVisibleRange,
      getVisibleLogicalRange: () => ({ from: 0, to: 10 }),
      setVisibleLogicalRange,
    })),
    applyOptions,
    remove,
    subscribeCrosshairMove: vi.fn(),
  });
  const library = {
    createChart: vi.fn(makeChart),
    CandlestickSeries: 'CandlestickSeries',
    HistogramSeries: 'HistogramSeries',
    PriceScaleMode: { Normal: 0 },
    CrosshairMode: { Normal: 0 },
    LineStyle: { Dashed: 2 },
    createSeriesMarkers: vi.fn<(series: unknown, markers: Array<{ time: number; text: string }>) => void>(),
  };
  return { addSeries, fitContent, getVisibleRange, setVisibleRange, setVisibleLogicalRange, applyOptions, remove, library };
});

vi.mock('@/components/explorer/loadChartLibrary', () => ({
  loadChartLibrary: vi.fn(() => Promise.resolve(chartHarness.library)),
}));

const studyA: StudyProvenance = {
  study_id: 'btc-is-study',
  strategy_id: APPROVED_STRATEGY_ID,
  strategy_version: APPROVED_STRATEGY_VERSION,
};

function makeAvailableChart(): Extract<Chart, { status: 'AVAILABLE' }> {
  const parsed = chartPacket.parse(structuredClone(fixture));
  if (parsed.chart.status !== 'AVAILABLE') throw new Error('Expected available chart');
  return parsed.chart;
}

describe('SF-485 strategy chart coverage disclosures and bounded C2 viewport controls', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    chartHarness.getVisibleRange.mockReset();
    chartHarness.getVisibleRange.mockReturnValue(null);
  });

  afterEach(() => {
    cleanup();
  });

  it('discloses leading-only incomplete partial interval with 1m Execution guidance (REV01)', async () => {
    const chart = makeAvailableChart();
    // Remove trailing 00:10 so there is NO trailing partial, and prepend 2 leading partial minutes (23:58, 23:59).
    const withoutTrailing = chart.view.candles.filter(c => c.bucket_start !== '2026-01-01T00:10:00+00:00');
    chart.view.candles = [
      { bucket_start: '2025-12-31T23:58:00+00:00', open: '100.0000', high: '103.00', low: '98.00', close: '101.00', volume: null },
      { bucket_start: '2025-12-31T23:59:00+00:00', open: '100.0000', high: '103.00', low: '98.00', close: '101.00', volume: null },
      ...withoutTrailing,
    ];

    render(<ConnectedChart chart={chart} study={studyA} />);
    await act(async () => { await Promise.resolve(); });

    const panel = screen.getByLabelText('Saved decision chart');
    expect(within(panel).getByText(
      /Omitted incomplete leading interval \[2025-12-31T23:55:00\+00:00 – 2026-01-01T00:00:00\+00:00\) \(2\/5m admitted\) — switch to 1m Execution for exact source bars\./,
    )).toBeInTheDocument();
    expect(within(panel).queryByText(/Omitted incomplete trailing interval/)).not.toBeInTheDocument();
  });

  it('preserves bidirectional UTC time-range intent with clamping, fallback, stale-capture clearing, reset, and study isolation (REV02 / REV03)', async () => {
    const t0000 = Date.parse('2026-01-01T00:00:00+00:00') / 1000;
    const t0001 = Date.parse('2026-01-01T00:01:00+00:00') / 1000;
    const t0005 = Date.parse('2026-01-01T00:05:00+00:00') / 1000;
    const t0006 = Date.parse('2026-01-01T00:06:00+00:00') / 1000;
    const t0008 = Date.parse('2026-01-01T00:08:00+00:00') / 1000;
    const t0009 = Date.parse('2026-01-01T00:09:00+00:00') / 1000;
    const t0010 = Date.parse('2026-01-01T00:10:00+00:00') / 1000;

    const chart = makeAvailableChart();
    chartHarness.getVisibleRange.mockReturnValue({ from: t0001, to: t0008 });
    const { rerender } = render(<ConnectedChart chart={chart} study={studyA} />);
    await act(async () => { await Promise.resolve(); });

    const panel = screen.getByLabelText('Saved decision chart');

    // 1. Bidirectional: 5m -> 1m restores representable range; 1m -> 5m clamps wider 1m range to 5m [00:00, 00:05].
    fireEvent.click(within(panel).getByRole('button', { name: '1m Execution' }));
    await act(async () => { await Promise.resolve(); });
    expect(chartHarness.setVisibleRange).toHaveBeenLastCalledWith({ from: t0001, to: t0008 });

    chartHarness.getVisibleRange.mockReturnValue({ from: t0000, to: t0010 });
    fireEvent.click(within(panel).getByRole('button', { name: '5m Strategy' }));
    await act(async () => { await Promise.resolve(); });
    expect(chartHarness.setVisibleRange).toHaveBeenLastCalledWith({ from: t0000, to: t0005 });

    // 2. Non-overlapping range when switching 1m -> 5m falls back to fitContent().
    chartHarness.getVisibleRange.mockReturnValue({ from: t0001, to: t0008 });
    fireEvent.click(within(panel).getByRole('button', { name: '1m Execution' }));
    await act(async () => { await Promise.resolve(); });
    chartHarness.setVisibleRange.mockClear();
    chartHarness.fitContent.mockClear();
    chartHarness.getVisibleRange.mockReturnValue({ from: t0006, to: t0009 });
    fireEvent.click(within(panel).getByRole('button', { name: '5m Strategy' }));
    await act(async () => { await Promise.resolve(); });
    expect(chartHarness.setVisibleRange).not.toHaveBeenCalled();
    expect(chartHarness.fitContent).toHaveBeenCalledTimes(1);

    // 3. Failed capture (null, then throw) after a successful capture clears prior range instead of restoring stale state.
    chartHarness.getVisibleRange.mockReturnValue({ from: t0001, to: t0008 });
    fireEvent.click(within(panel).getByRole('button', { name: '1m Execution' }));
    await act(async () => { await Promise.resolve(); });
    chartHarness.setVisibleRange.mockClear();
    chartHarness.fitContent.mockClear();
    chartHarness.getVisibleRange.mockReturnValue(null);
    fireEvent.click(within(panel).getByRole('button', { name: '5m Strategy' }));
    await act(async () => { await Promise.resolve(); });
    expect(chartHarness.setVisibleRange).not.toHaveBeenCalled();
    expect(chartHarness.fitContent).toHaveBeenCalledTimes(1);

    chartHarness.getVisibleRange.mockImplementation(() => { throw new Error('RANGE_UNAVAILABLE'); });
    chartHarness.setVisibleRange.mockClear();
    chartHarness.fitContent.mockClear();
    fireEvent.click(within(panel).getByRole('button', { name: '1m Execution' }));
    await act(async () => { await Promise.resolve(); });
    expect(chartHarness.setVisibleRange).not.toHaveBeenCalled();
    expect(chartHarness.fitContent).toHaveBeenCalledTimes(1);

    // 4. Reset chart clears saved range so a subsequent switch with null capture falls back to fitContent().
    chartHarness.getVisibleRange.mockReset();
    chartHarness.getVisibleRange.mockReturnValue({ from: t0000, to: t0005 });
    fireEvent.click(within(panel).getByRole('button', { name: '5m Strategy' }));
    await act(async () => { await Promise.resolve(); });
    chartHarness.fitContent.mockClear();
    fireEvent.click(within(panel).getByRole('button', { name: 'Reset chart' }));
    expect(chartHarness.fitContent).toHaveBeenCalledTimes(1);
    chartHarness.getVisibleRange.mockReturnValue(null);
    chartHarness.setVisibleRange.mockClear();
    chartHarness.fitContent.mockClear();
    fireEvent.click(within(panel).getByRole('button', { name: '1m Execution' }));
    await act(async () => { await Promise.resolve(); });
    expect(chartHarness.setVisibleRange).not.toHaveBeenCalled();
    expect(chartHarness.fitContent).toHaveBeenCalledTimes(1);

    // 5. Study/decision identity isolation + A -> B -> A non-resurrection:
    // switching to study B clears study A's saved range so returning to study A does not resurrect it.
    chartHarness.getVisibleRange.mockReturnValue({ from: t0000, to: t0005 });
    fireEvent.click(within(panel).getByRole('button', { name: '5m Strategy' }));
    await act(async () => { await Promise.resolve(); });
    const studyB: StudyProvenance = { ...studyA, study_id: 'other-btc-study' };
    chartHarness.setVisibleRange.mockClear();
    chartHarness.fitContent.mockClear();
    rerender(<ConnectedChart chart={makeAvailableChart()} study={studyB} />);
    await act(async () => { await Promise.resolve(); });
    expect(chartHarness.setVisibleRange).not.toHaveBeenCalled();
    expect(chartHarness.fitContent).toHaveBeenCalledTimes(1);

    // Return B -> A: saved range from A was consumed/cleared on B, so A falls back to fitContent().
    chartHarness.setVisibleRange.mockClear();
    chartHarness.fitContent.mockClear();
    rerender(<ConnectedChart chart={makeAvailableChart()} study={studyA} />);
    await act(async () => { await Promise.resolve(); });
    expect(chartHarness.setVisibleRange).not.toHaveBeenCalled();
    expect(chartHarness.fitContent).toHaveBeenCalledTimes(1);

    // 6. Single-bar 5m series falls back cleanly to fitContent() when switching 1m -> 5m.
    const singleBarChart = makeAvailableChart();
    singleBarChart.view.candles = singleBarChart.view.candles.slice(0, 6);
    rerender(<ConnectedChart chart={singleBarChart} study={studyA} />);
    await act(async () => { await Promise.resolve(); });
    chartHarness.getVisibleRange.mockReturnValue({ from: t0000, to: t0005 });
    fireEvent.click(within(panel).getByRole('button', { name: '1m Execution' }));
    await act(async () => { await Promise.resolve(); });
    chartHarness.setVisibleRange.mockClear();
    chartHarness.fitContent.mockClear();
    chartHarness.getVisibleRange.mockReturnValue({ from: t0000, to: t0005 });
    fireEvent.click(within(panel).getByRole('button', { name: '5m Strategy' }));
    await act(async () => { await Promise.resolve(); });
    expect(chartHarness.setVisibleRange).not.toHaveBeenCalled();
    expect(chartHarness.fitContent).toHaveBeenCalledTimes(1);
  });
});
