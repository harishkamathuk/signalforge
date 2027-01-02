import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import fixture from '../../../../tests/fixtures/sf367/chart-v1.json';
import { ConnectedChart } from '@/components/workstation/ConnectedChart';
import { ConnectedEntry } from '@/components/workstation/ConnectedWorkspace';
import { chartPacket } from '@/research/chart-contract';
import { ConnectedFailure, type ConnectedRequest, type ConnectedSnapshot } from '@/research/connected-client';
import type { Decision } from '@/research/connected-contract';

const mockHook = vi.hoisted(() => {
  const initialRequest: ConnectedRequest = {
    mode: 'AUTHENTIC',
    study: 'btc-is-study',
    decision: null,
    query: 'sort=newest&limit=50',
    cursor: null,
  };
  const state: {
    request: ConnectedRequest;
    snapshot: ConnectedSnapshot | null;
    failure: ConnectedFailure | null;
    active: boolean;
    revalidating: boolean;
    leaseExpired: boolean;
    lastValidatedAt: number | null;
    renewalScope: 'FULL';
    notice: string;
    change: ReturnType<typeof vi.fn>;
    refresh: ReturnType<typeof vi.fn>;
    setNotice: ReturnType<typeof vi.fn>;
  } = {
    request: initialRequest,
    snapshot: null,
    failure: null,
    active: true,
    revalidating: false,
    leaseExpired: false,
    lastValidatedAt: Date.UTC(2026, 11, 26, 12, 0, 0),
    renewalScope: 'FULL',
    notice: '',
    change: vi.fn(),
    refresh: vi.fn(),
    setNotice: vi.fn(),
  };
  return { state };
});

vi.mock('@/research/use-connected-workspace', () => ({
  useConnectedWorkspace: () => mockHook.state,
}));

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

function makeChartView(withVolume: boolean) {
  const parsed = chartPacket.parse(structuredClone(fixture));
  if (parsed.chart.status !== 'AVAILABLE') throw new Error('Expected available chart fixture');
  if (withVolume) {
    parsed.chart.view.units.volume_unit = 'CONTRACT_COUNT';
    parsed.chart.view.candles = parsed.chart.view.candles.map((c, idx) => ({ ...c, volume: 100 + idx }));
  } else {
    parsed.chart.view.units.volume_unit = 'UNAVAILABLE';
    parsed.chart.view.candles = parsed.chart.view.candles.map(c => ({ ...c, volume: null }));
  }
  return parsed.chart;
}

function makeSnapshot(withChart = true): ConnectedSnapshot {
  const d1: Decision = {
    decision_id: fixture.decision_id,
    decision_end_utc: fixture.decision_id,
    scenarios: [
      { path: 'BTC_OHLC_PATH_V1', profile: 'REFERENCE_RAW', category: 'TARGET', membership: 'CREATED' },
      { path: 'BTC_OLHC_PATH_V1', profile: 'REFERENCE_RAW', category: 'STOP', membership: 'CREATED' },
      { path: 'BTC_OHLC_PATH_V1', profile: 'ADVERSE_RAW', category: 'EXPIRED', membership: 'CREATED' },
      { path: 'BTC_OLHC_PATH_V1', profile: 'ADVERSE_RAW', category: 'BLOCKED', membership: 'BLOCKED' },
    ],
  };
  const d2: Decision = {
    decision_id: '2025-11-01T00:10:00+00:00',
    decision_end_utc: '2025-11-01T00:10:00+00:00',
    scenarios: [
      { path: 'BTC_OHLC_PATH_V1', profile: 'REFERENCE_RAW', category: 'BLOCKED', membership: 'BLOCKED' },
      { path: 'BTC_OLHC_PATH_V1', profile: 'REFERENCE_RAW', category: 'BLOCKED', membership: 'BLOCKED' },
      { path: 'BTC_OHLC_PATH_V1', profile: 'ADVERSE_RAW', category: 'BLOCKED', membership: 'BLOCKED' },
      { path: 'BTC_OLHC_PATH_V1', profile: 'ADVERSE_RAW', category: 'BLOCKED', membership: 'BLOCKED' },
    ],
  };
  return {
    study: {
      study_id: 'btc-is-study',
      is_start: '2025-10-31T00:00:00+00:00',
      is_end: '2026-07-01T00:00:00+00:00',
      unique_actionable: 4690,
      strategy_id: 'btc_momentum_baseline_v0',
      strategy_version: '0.1.0-experimental',
      scenarios: [
        { path: 'BTC_OHLC_PATH_V1', profile: 'REFERENCE_RAW' },
        { path: 'BTC_OLHC_PATH_V1', profile: 'REFERENCE_RAW' },
        { path: 'BTC_OHLC_PATH_V1', profile: 'ADVERSE_RAW' },
        { path: 'BTC_OLHC_PATH_V1', profile: 'ADVERSE_RAW' },
      ],
      metadata_availability: { status: 'UNAVAILABLE', reason_code: 'NOT_PERSISTED' },
    },
    inventory: {
      schema: 'sf335-research-inventory-v1',
      window: 'IS',
      execution_valid: false,
      certainty: 'SCENARIO_CONDITIONED',
      unique_actionable: 4690,
      lifecycle_candidates_not_chart_qualified: 4617,
      exact_split_decisions: 1,
      scenarios: [
        { path: 'BTC_OHLC_PATH_V1', profile: 'REFERENCE_RAW', actionable: 4690, created: 2000, completed_modeled: 1500, blocked: 2690, target: 900, stop: 600, expired: 400, censored: 50, unsupported: 50 },
        { path: 'BTC_OLHC_PATH_V1', profile: 'REFERENCE_RAW', actionable: 4690, created: 2000, completed_modeled: 1500, blocked: 2690, target: 850, stop: 650, expired: 400, censored: 50, unsupported: 50 },
        { path: 'BTC_OHLC_PATH_V1', profile: 'ADVERSE_RAW', actionable: 4690, created: 1900, completed_modeled: 1400, blocked: 2790, target: 700, stop: 700, expired: 400, censored: 50, unsupported: 50 },
        { path: 'BTC_OLHC_PATH_V1', profile: 'ADVERSE_RAW', actionable: 4690, created: 1900, completed_modeled: 1400, blocked: 2790, target: 650, stop: 750, expired: 400, censored: 50, unsupported: 50 },
      ],
    },
    page: {
      schema: 'sf-research-api-v1',
      data_mode: 'AUTHENTIC',
      execution_valid: false,
      certainty: 'SCENARIO_CONDITIONED',
      window: 'IS',
      study_id: 'btc-is-study',
      decisions: [d1, d2],
      total: 4690,
      offset: 0,
      limit: 50,
      has_more: true,
      next_offset: 50,
      continuation: 'a'.repeat(64),
    },
    detail: {
      schema: 'sf-research-api-v1',
      data_mode: 'AUTHENTIC',
      execution_valid: false,
      certainty: 'SCENARIO_CONDITIONED',
      window: 'IS',
      study_id: 'btc-is-study',
      decision: d1,
      detailed_lifecycle: { status: 'UNAVAILABLE', reason_code: 'NOT_PERSISTED' },
      economics: { status: 'WITHHELD', reason_code: 'NOT_APPROVED' },
      chart: { status: 'UNAVAILABLE', reason_code: 'UNSUPPORTED' },
    },
    chart: withChart ? makeChartView(true) : { status: 'UNAVAILABLE', reason_code: 'UNSUPPORTED' },
    populationReview: 'AUTHENTIC',
  };
}

beforeEach(() => {
  window.history.replaceState({}, '', '/?mode=connected-authentic');
  mockHook.state.change.mockReset();
  mockHook.state.refresh.mockReset();
  mockHook.state.setNotice.mockReset();
  mockHook.state.snapshot = makeSnapshot(true);
  mockHook.state.failure = null;
  mockHook.state.active = true;
  mockHook.state.revalidating = false;
  mockHook.state.leaseExpired = false;
  mockHook.state.lastValidatedAt = Date.UTC(2026, 11, 26, 12, 0, 0);
  mockHook.state.notice = '';
  chartHarness.addSeries.mockClear();
  chartHarness.fitContent.mockClear();
  chartHarness.setVisibleLogicalRange.mockClear();
  chartHarness.applyOptions.mockClear();
  chartHarness.library.createChart.mockClear();
});

afterEach(() => {
  cleanup();
});

describe('SF-437 & SF-438 Authentic Atlas Research Workstation', () => {
  it('renders authentic workstation shell with zero fictional fallback, 4-scenario badges, and prev/next navigation', async () => {
    render(<ConnectedEntry authentic />);
    await act(async () => { await Promise.resolve(); });

    expect(screen.getByText('CONNECTED AUTHENTIC · IS ONLY')).toBeInTheDocument();
    expect(screen.queryByText(/Switch to fixture mode/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/24 fictional records/i)).not.toBeInTheDocument();
    expect(screen.getByText(/Authentic population integration — NOT VERIFIED/)).toBeInTheDocument();
    expect(screen.getByText('TGT')).toBeInTheDocument();
    expect(screen.getByText('STP')).toBeInTheDocument();
    expect(screen.getByText('EXP')).toBeInTheDocument();

    // Next decision button advances within loaded page.
    fireEvent.click(screen.getByRole('button', { name: 'Next decision' }));
    expect(mockHook.state.change).toHaveBeenCalledWith(
      expect.objectContaining({ decision: '2025-11-01T00:10:00+00:00' }),
    );
  });

  it('renders chart toolbar controls, conditional volume pane, 4-scenario grid and bucket-level timeline', async () => {
    render(<ConnectedChart chart={makeChartView(true)} />);
    await act(async () => { await Promise.resolve(); });

    expect(chartHarness.library.createChart).toHaveBeenCalledTimes(1);
    expect(chartHarness.addSeries).toHaveBeenCalledWith('CandlestickSeries', expect.any(Object));
    expect(chartHarness.addSeries).toHaveBeenCalledWith('HistogramSeries', expect.any(Object), 1);

    fireEvent.click(screen.getByRole('button', { name: 'Zoom in' }));
    expect(chartHarness.setVisibleLogicalRange).toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Reset chart' }));
    expect(chartHarness.fitContent).toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Toggle crosshair' }));
    expect(chartHarness.applyOptions).toHaveBeenCalled();

    expect(screen.getByLabelText('Four-scenario comparison')).toBeInTheDocument();
    expect(screen.getByLabelText('Decision timeline')).toBeInTheDocument();
    expect(screen.getByText(/Events are assigned to one-minute buckets/)).toBeInTheDocument();
  });

  it('omits volume histogram series when volume_unit is UNAVAILABLE', async () => {
    render(<ConnectedChart chart={makeChartView(false)} />);
    await act(async () => { await Promise.resolve(); });

    expect(chartHarness.addSeries).toHaveBeenCalledWith('CandlestickSeries', expect.any(Object));
    expect(chartHarness.addSeries).not.toHaveBeenCalledWith('HistogramSeries', expect.any(Object), 1);
    expect(screen.getAllByText(/Volume UNAVAILABLE/).length).toBeGreaterThanOrEqual(1);
  });

  it('switches across all four in-shell supporting views from ConnectedSnapshot without changing pathname', async () => {
    render(<ConnectedEntry authentic />);
    await act(async () => { await Promise.resolve(); });

    fireEvent.click(screen.getByRole('button', { name: 'Overview' }));
    expect(screen.getByLabelText('Study overview')).toBeInTheDocument();
    expect(screen.getAllByText(/Withheld — NOT_APPROVED/).length).toBeGreaterThanOrEqual(4);
    expect(window.location.pathname).toBe('/');

    fireEvent.click(screen.getByRole('button', { name: 'Scenario Analysis' }));
    expect(screen.getByLabelText('Scenario analysis')).toBeInTheDocument();
    expect(screen.getByText(/not supplied by v1 API/)).toBeInTheDocument();
    // Clicking Inspect jumps back to Trading Decisions for that decision.
    fireEvent.click(screen.getByRole('button', { name: 'Inspect' }));
    expect(mockHook.state.change).toHaveBeenCalledWith(
      expect.objectContaining({ decision: fixture.decision_id }),
    );
    expect(screen.getByLabelText('Trading decisions')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Backtest Studies' }));
    expect(screen.getByLabelText('Backtest studies')).toBeInTheDocument();
    expect(screen.getAllByText('btc_momentum_baseline_v0 · 0.1.0-experimental').length).toBeGreaterThanOrEqual(2);

    const nav = screen.getByRole('navigation', { name: 'Connected workspace navigation' });
    fireEvent.click(within(nav).getByRole('button', { name: 'Data & Diagnostics' }));
    expect(screen.getByLabelText('Data and diagnostics')).toBeInTheDocument();
    expect(screen.getByText(/SEALED · NOT_APPROVED/)).toBeInTheDocument();
    expect(window.location.pathname).toBe('/');
  });

  it('fails closed on denied/disconnected state and on invalid query parameters', async () => {
    mockHook.state.snapshot = null;
    mockHook.state.failure = new ConnectedFailure('EVIDENCE_UNAVAILABLE', true);
    render(<ConnectedEntry authentic />);
    await act(async () => { await Promise.resolve(); });

    expect(screen.getByRole('alert')).toHaveTextContent(
      'Evidence denied or unavailable (503): the backend does not distinguish access revocation from evidence invalidation. No data is displayed.',
    );
    expect(screen.queryByLabelText('Connected decisions')).not.toBeInTheDocument();
    cleanup();

    window.history.replaceState({}, '', '/?mode=connected-authentic&extra=1');
    render(<ConnectedEntry authentic />);
    await act(async () => { await Promise.resolve(); });
    expect(screen.getByRole('alert')).toHaveTextContent('Invalid connected selection.');
  });

  it('derives diagnostics window from snapshot and withdraws study dates when snapshot is null (REV-01 & REV-03)', async () => {
    const { rerender } = render(<ConnectedEntry authentic />);
    await act(async () => { await Promise.resolve(); });

    const nav = screen.getByRole('navigation', { name: 'Connected workspace navigation' });
    fireEvent.click(within(nav).getByRole('button', { name: 'Overview' }));
    expect(screen.getByLabelText('Study overview')).toBeInTheDocument();

    // Withdraw snapshot (e.g. lease expiry / disconnect) while on a supporting view.
    mockHook.state.snapshot = null;
    mockHook.state.failure = new ConnectedFailure('DISCONNECTED', true);
    rerender(<ConnectedEntry authentic />);
    expect(screen.queryByLabelText('Study overview')).not.toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('Disconnected or response deadline exceeded. No data is displayed.');

    // Diagnostics view must not show hardcoded IS dates when snapshot is null.
    fireEvent.click(within(nav).getByRole('button', { name: 'Data & Diagnostics' }));
    expect(screen.getByText('IS only — window not established')).toBeInTheDocument();
    expect(screen.queryByText(/2025-10-31T00:00:00\+00:00/)).not.toBeInTheDocument();
  });

  it('separates validity boundaries from chronological timeline events and switches scenarios cleanly (REV-02 & REV-03)', async () => {
    render(<ConnectedChart chart={makeChartView(true)} />);
    await act(async () => { await Promise.resolve(); });

    const timeline = screen.getByLabelText('Decision timeline');
    const eventItems = within(timeline).getAllByRole('listitem');
    expect(eventItems.map(item => item.textContent)).not.toContainEqual(expect.stringContaining('Valid until boundary'));
    expect(within(timeline).getByLabelText('Validity boundaries')).toHaveTextContent('Valid until boundary:');

    // Switch to BLOCKED scenario (Adverse OLHC) and back to Reference OHLC.
    const grid = screen.getByLabelText('Four-scenario comparison');
    fireEvent.click(within(grid).getByRole('button', { name: 'Adverse OLHC' }));
    await act(async () => { await Promise.resolve(); });
    expect(within(grid).getByRole('button', { name: 'Adverse OLHC' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.queryByText(/Gross modeled R/)).not.toBeInTheDocument();
    expect(within(timeline).queryByLabelText('Validity boundaries')).not.toBeInTheDocument();

    fireEvent.click(within(grid).getByRole('button', { name: 'Reference OHLC' }));
    await act(async () => { await Promise.resolve(); });
    expect(screen.getByText('Gross modeled R · WITHHELD / NOT_APPROVED')).toBeInTheDocument();
  });

  it('applies and clears filters in Trading Decisions view (REV-03)', async () => {
    render(<ConnectedEntry authentic />);
    await act(async () => { await Promise.resolve(); });

    fireEvent.change(screen.getByLabelText('UTC timestamp search'), { target: { value: '2025-11-01' } });
    fireEvent.change(screen.getByLabelText('Category'), { target: { value: 'BLOCKED' } });
    fireEvent.change(screen.getByLabelText('Sort'), { target: { value: 'oldest' } });
    fireEvent.click(screen.getByRole('button', { name: 'Apply filters' }));

    expect(mockHook.state.change).toHaveBeenLastCalledWith(
      expect.objectContaining({
        query: 'sort=oldest&limit=50&search=2025-11-01&path=BTC_OHLC_PATH_V1&profile=REFERENCE_RAW&category=BLOCKED',
        cursor: null,
        decision: null,
      }),
    );

    fireEvent.click(screen.getByRole('button', { name: 'Clear' }));
    expect(mockHook.state.change).toHaveBeenLastCalledWith(
      expect.objectContaining({
        query: 'sort=newest&limit=50',
        cursor: null,
        decision: null,
      }),
    );
  });

  it('withholds protected content with explicit lease-expiry UX across views and recovers only on valid snapshot (SF-456)', async () => {
    const { rerender } = render(<ConnectedEntry authentic />);
    await act(async () => { await Promise.resolve(); });

    const nav = screen.getByRole('navigation', { name: 'Connected workspace navigation' });
    fireEvent.click(within(nav).getByRole('button', { name: 'Scenario Analysis' }));
    expect(screen.getByLabelText('Scenario analysis')).toBeInTheDocument();

    // Expire the 15s evidence lease without a backend failure code.
    mockHook.state.snapshot = null;
    mockHook.state.failure = null;
    mockHook.state.leaseExpired = true;
    mockHook.state.lastValidatedAt = null;
    rerender(<ConnectedEntry authentic />);

    expect(screen.queryByLabelText('Scenario analysis')).not.toBeInTheDocument();
    expect(screen.queryByText('Loading connected research session…')).not.toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent(
      'Evidence lease expired without a completed renewal. Protected evidence is withheld until revalidation succeeds.',
    );
    expect(screen.getByRole('status')).toHaveTextContent(/authorised lease expired/);
    expect(screen.getByRole('navigation', { name: 'Connected workspace navigation' })).toBeInTheDocument();
    expect(screen.getByLabelText('Data validity: Expired')).toBeInTheDocument();
    expect(screen.getByLabelText('Access authority: Unverified')).toBeInTheDocument();

    // Diagnostics view reports lease expiry truthfully without IS study dates.
    fireEvent.click(within(nav).getByRole('button', { name: 'Data & Diagnostics' }));
    expect(screen.getByText('Evidence lease expired · Evidence withheld')).toBeInTheDocument();
    expect(screen.queryByText('Revalidating…')).not.toBeInTheDocument();
    expect(screen.getByText('IS only — window not established')).toBeInTheDocument();

    // Manual Revalidate triggers refresh; protected content returns only after valid snapshot.
    const [revalidateButton] = screen.getAllByRole('button', { name: 'Revalidate' });
    expect(revalidateButton).toBeDefined();
    if (revalidateButton) fireEvent.click(revalidateButton);
    expect(mockHook.state.refresh).toHaveBeenCalled();

    mockHook.state.snapshot = makeSnapshot(true);
    mockHook.state.leaseExpired = false;
    mockHook.state.lastValidatedAt = Date.UTC(2026, 11, 27, 8, 30, 0);
    rerender(<ConnectedEntry authentic />);
    fireEvent.click(within(nav).getByRole('button', { name: 'Scenario Analysis' }));
    expect(screen.getByLabelText('Scenario analysis')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Data validity: Verified')).toBeInTheDocument();
  });

  it('shows truthful inactive/offline withheld state rather than loading when session is inactive (SF-456)', async () => {
    mockHook.state.snapshot = null;
    mockHook.state.failure = null;
    mockHook.state.leaseExpired = false;
    mockHook.state.active = false;
    mockHook.state.lastValidatedAt = null;
    mockHook.state.notice = 'Disconnected. Reconnect and refresh.';
    render(<ConnectedEntry authentic />);
    await act(async () => { await Promise.resolve(); });

    expect(screen.queryByText('Loading connected research session…')).not.toBeInTheDocument();
    expect(screen.getByText(/Connected session is inactive or offline/)).toBeInTheDocument();
    expect(screen.getByText('Disconnected. Reconnect and refresh.')).toBeInTheDocument();
    expect(screen.getByRole('navigation', { name: 'Connected workspace navigation' })).toBeInTheDocument();
  });

  it('explains verified Option A denial codes across supporting views and restores only after valid revalidation (SF-456)', async () => {
    const { rerender } = render(<ConnectedEntry authentic />);
    await act(async () => { await Promise.resolve(); });

    const nav = screen.getByRole('navigation', { name: 'Connected workspace navigation' });
    fireEvent.click(within(nav).getByRole('button', { name: 'Backtest Studies' }));
    expect(screen.getByLabelText('Backtest studies')).toBeInTheDocument();

    const cases: ReadonlyArray<[ConnectedFailure, RegExp, string, string]> = [
      [
        new ConnectedFailure('TRANSPORT_DENIED', false),
        /Transport or access denied \(403\/405\)\. The specific rejection reason is not available\. No data is displayed\./,
        'Access authority: Unavailable',
        'Data validity: Not checked',
      ],
      [
        new ConnectedFailure('EVIDENCE_UNAVAILABLE', true),
        /does not distinguish access revocation from evidence invalidation/,
        'Access authority: Unavailable',
        'Data validity: Unavailable',
      ],
      [
        new ConnectedFailure('INVALID_RESPONSE', true),
        /Invalid or incompatible backend response/,
        'Access authority: Unverified',
        'Data validity: Unavailable',
      ],
      [
        new ConnectedFailure('STALE_CONTINUATION', true),
        /Continuation invalidated\. Returned to the first page\./,
        'Access authority: Unverified',
        'Data validity: Unavailable',
      ],
    ];

    for (const [failure, expectedAlert, accessLabel, dataLabel] of cases) {
      mockHook.state.snapshot = null;
      mockHook.state.failure = failure;
      mockHook.state.lastValidatedAt = null;
      rerender(<ConnectedEntry authentic />);

      expect(screen.queryByLabelText('Backtest studies')).not.toBeInTheDocument();
      expect(screen.getByRole('alert')).toHaveTextContent(expectedAlert);
      expect(screen.getByLabelText(accessLabel)).toBeInTheDocument();
      expect(screen.getByLabelText(dataLabel)).toBeInTheDocument();
      expect(screen.getByRole('navigation', { name: 'Connected workspace navigation' })).toBeInTheDocument();
    }

    mockHook.state.snapshot = makeSnapshot(true);
    mockHook.state.failure = null;
    mockHook.state.lastValidatedAt = Date.UTC(2026, 11, 27, 8, 35, 0);
    rerender(<ConnectedEntry authentic />);
    expect(screen.getByLabelText('Backtest studies')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('defaults to 5m Strategy view across full admitted lifecycle with exact-time containing-bar annotations and 1m Execution toggle (SF-450 / SF-485)', async () => {
    render(<ConnectedEntry authentic />);
    await act(async () => { await Promise.resolve(); });

    const panel = screen.getByLabelText('Saved decision chart');
    const tfGroup = within(panel).getByRole('group', { name: 'Chart timeframe' });
    const btn5m = within(tfGroup).getByRole('button', { name: '5m Strategy' });
    const btn1m = within(tfGroup).getByRole('button', { name: '1m Execution' });
    expect(btn5m).toHaveAttribute('aria-pressed', 'true');
    expect(btn5m).not.toBeDisabled();
    expect(btn1m).toHaveAttribute('aria-pressed', 'false');

    // Full admitted 5m lifecycle coverage, pre-signal disclosure, omitted 1m tail disclosure, and open-labelled readout.
    expect(within(panel).getByText('Derived 5m strategy candles')).toBeInTheDocument();
    expect(within(panel).getByText(/2 completed 5m candles admitted \(signal, 1 post-decision lifecycle\)/)).toBeInTheDocument();
    expect(within(panel).getByText(/No pre-signal 5m history in admitted context/)).toBeInTheDocument();
    expect(within(panel).getByText(/Omitted incomplete trailing interval \[2026-01-01T00:10:00\+00:00 – 2026-01-01T00:15:00\+00:00\) \(1\/5m admitted\)/)).toBeInTheDocument();
    expect(within(panel).getByLabelText('Exact candle')).toHaveTextContent(
      '5m Signal candle [2026-01-01T00:00:00+00:00 – 2026-01-01T00:05:00+00:00) · Available 2026-01-01T00:05:00+00:00',
    );

    // Containing-bar annotations carry exact saved 1m UTC timestamps for ARMED/Entry and Exit.
    expect(chartHarness.library.createSeriesMarkers).toHaveBeenCalled();
    const last5mMarkers = chartHarness.library.createSeriesMarkers.mock.calls.at(-1)?.[1] ?? [];
    expect(last5mMarkers).toEqual([
      expect.objectContaining({ time: Date.parse('2026-01-01T00:00:00+00:00') / 1000, text: 'Signal' }),
      expect.objectContaining({ time: Date.parse('2026-01-01T00:05:00+00:00') / 1000, text: 'ARMED · Entry (00:05 UTC)' }),
      expect.objectContaining({ time: Date.parse('2026-01-01T00:05:00+00:00') / 1000, text: 'Exit TARGET (00:07 UTC)' }),
    ]);

    // Exact 1m lifecycle timestamps remain preserved in Decision timeline.
    const timeline = within(panel).getByLabelText('Decision timeline');
    expect(timeline).toHaveTextContent('2026-01-01T00:07:00+00:00');

    // Switching to 1m Execution restores observed 1m candles and exact 1m lifecycle markers.
    fireEvent.click(btn1m);
    await act(async () => { await Promise.resolve(); });
    expect(within(panel).getByRole('button', { name: '1m Execution' })).toHaveAttribute('aria-pressed', 'true');
    expect(within(panel).getByText('Observed 1m candles')).toBeInTheDocument();
    const last1mMarkers = chartHarness.library.createSeriesMarkers.mock.calls.at(-1)?.[1] ?? [];
    expect(last1mMarkers.length).toBeGreaterThan(1);
    expect(last1mMarkers.some(m => m.text === 'Modeled entry')).toBe(true);
  });

  it('surfaces omitted-interval terminal event in lifecycle callout without snapping backward onto earlier 5m bar (SF-485 AC-R4)', async () => {
    const snap = makeSnapshot(true);
    if (snap.chart && snap.chart.status === 'AVAILABLE') {
      // Fixture has 00:00..00:10 (2 complete 5m bars + 1m omitted tail 00:10).
      // Move exit into the omitted 00:10 minute so no completed containing 5m bar exists for exit.
      const refLane = snap.chart.view.lanes.REFERENCE_RAW.BTC_OHLC_PATH_V1;
      if (refLane.membership === 'CREATED') {
        refLane.exit_bucket = '2026-01-01T00:10:00+00:00';
        refLane.terminal_event_bucket = '2026-01-01T00:10:00+00:00';
      }
    }
    mockHook.state.snapshot = snap;
    render(<ConnectedEntry authentic />);
    await act(async () => { await Promise.resolve(); });

    const panel = screen.getByLabelText('Saved decision chart');
    const callout = within(panel).getByLabelText('Omitted-interval lifecycle events');
    expect(callout).toHaveTextContent('Modeled exit (TARGET): 2026-01-01T00:10:00+00:00');
    expect(callout).toHaveTextContent('omitted [2026-01-01T00:10:00+00:00 – 2026-01-01T00:15:00+00:00) (1/5m admitted)');

    const last5mMarkers = chartHarness.library.createSeriesMarkers.mock.calls.at(-1)?.[1] ?? [];
    expect(last5mMarkers.some(m => m.text.includes('Exit'))).toBe(false);
  });

  it('fails closed on 5m Strategy view when study strategy provenance is unavailable (SF-450)', async () => {
    const snap = makeSnapshot(true);
    snap.study = { ...snap.study, strategy_id: null, strategy_version: null };
    mockHook.state.snapshot = snap;
    render(<ConnectedEntry authentic />);
    await act(async () => { await Promise.resolve(); });

    const panel = screen.getByLabelText('Saved decision chart');
    const tfGroup = within(panel).getByRole('group', { name: 'Chart timeframe' });
    expect(within(tfGroup).getByRole('button', { name: '5m Strategy' })).toBeDisabled();
    expect(within(tfGroup).getByRole('button', { name: '1m Execution' })).toHaveAttribute('aria-pressed', 'true');
    expect(within(panel).getByText(/Strategy timeframe \(5m\) unavailable/)).toBeInTheDocument();
    expect(within(panel).getByText('Observed 1m candles')).toBeInTheDocument();
  });

  it('does not recreate chart on unchanged renewal rerenders in either 5m Strategy or 1m Execution mode (REV-01)', async () => {
    const { rerender } = render(<ConnectedEntry authentic />);
    await act(async () => { await Promise.resolve(); });

    const callsAfter5mInit = chartHarness.library.createChart.mock.calls.length;
    expect(callsAfter5mInit).toBe(1);

    // Simulate unchanged renewal commit (new lastValidatedAt + fresh study wrapper, same chart reference).
    if (mockHook.state.snapshot) {
      mockHook.state.snapshot = {
        ...mockHook.state.snapshot,
        study: { ...mockHook.state.snapshot.study },
      };
    }
    mockHook.state.lastValidatedAt = Date.UTC(2026, 11, 27, 14, 0, 10);
    rerender(<ConnectedEntry authentic />);
    await act(async () => { await Promise.resolve(); });
    expect(chartHarness.library.createChart).toHaveBeenCalledTimes(callsAfter5mInit);

    // Switch to 1m Execution and verify unchanged renewal does not recreate the 1m chart either.
    const panel = screen.getByLabelText('Saved decision chart');
    fireEvent.click(within(panel).getByRole('button', { name: '1m Execution' }));
    await act(async () => { await Promise.resolve(); });
    const callsAfter1mSwitch = chartHarness.library.createChart.mock.calls.length;
    expect(callsAfter1mSwitch).toBe(callsAfter5mInit + 1);

    mockHook.state.lastValidatedAt = Date.UTC(2026, 11, 27, 14, 0, 20);
    rerender(<ConnectedEntry authentic />);
    await act(async () => { await Promise.resolve(); });
    expect(chartHarness.library.createChart).toHaveBeenCalledTimes(callsAfter1mSwitch);
  });

  it('preserves timeframe recovery controls when chart rendering fails on precision collision (REV-03)', async () => {
    const snap = makeSnapshot(true);
    if (snap.chart && snap.chart.status === 'AVAILABLE') {
      // Force IEEE-754 precision collision in candle OHLC so strategyCoordinates throws UNREPRESENTABLE_PRICE.
      const firstCandle = snap.chart.view.candles[0];
      if (firstCandle) {
        firstCandle.open = '100.0000000000000001';
        firstCandle.high = '100.0000000000000002';
      }
    }
    mockHook.state.snapshot = snap;
    render(<ConnectedEntry authentic />);
    await act(async () => { await Promise.resolve(); });

    const panel = screen.getByLabelText('Saved decision chart');
    expect(within(panel).getByRole('alert')).toHaveTextContent('Chart unavailable. Exact prices could not be displayed safely.');
    expect(within(panel).queryByLabelText('Saved candle chart')).not.toBeInTheDocument();
    // Timeframe recovery controls remain visible and interactive even in failed state.
    const tfGroup = within(panel).getByRole('group', { name: 'Chart timeframe' });
    expect(within(tfGroup).getByRole('button', { name: '5m Strategy' })).toHaveAttribute('aria-pressed', 'true');
    const btn1m = within(tfGroup).getByRole('button', { name: '1m Execution' });
    expect(btn1m).not.toBeDisabled();
    fireEvent.click(btn1m);
    await act(async () => { await Promise.resolve(); });
    expect(within(panel).getByRole('button', { name: '1m Execution' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('displays exact saved gross modeled R per lane and clears all values on fail-closed withdrawal (SF-514)', async () => {
    const snap = makeSnapshot(true);
    if (snap.chart && snap.chart.status === 'AVAILABLE') {
      const refOhlc = snap.chart.view.lanes.REFERENCE_RAW.BTC_OHLC_PATH_V1;
      const refOlhc = snap.chart.view.lanes.REFERENCE_RAW.BTC_OLHC_PATH_V1;
      const advOhlc = snap.chart.view.lanes.ADVERSE_RAW.BTC_OHLC_PATH_V1;
      if (refOhlc.membership === 'CREATED') {
        refOhlc.r = { status: 'SAVED', value: '1.50' };
      }
      if (refOlhc.membership === 'CREATED') {
        refOlhc.r = { status: 'SAVED', value: '-1E-7' };
      }
      if (advOhlc.membership === 'CREATED') {
        advOhlc.r = { status: 'NOT_APPLICABLE', reason_code: 'NO_FILL' };
      }
    }
    mockHook.state.snapshot = snap;
    const { rerender } = render(<ConnectedEntry authentic />);
    await act(async () => { await Promise.resolve(); });

    const grid = screen.getByLabelText('Four-scenario comparison');
    expect(within(grid).getByText('1.50R')).toBeInTheDocument();
    expect(within(grid).getByText('-1E-7R')).toBeInTheDocument();
    expect(within(grid).getAllByText('No fill').length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText('Gross modeled R · 1.50')).toBeInTheDocument();
    expect(screen.getByText(/Before costs · scenario-conditioned · execution validity not established/)).toBeInTheDocument();

    // Switch to Reference OLHC to inspect exact exponent-notation R string.
    fireEvent.click(within(grid).getByRole('button', { name: 'Reference OLHC' }));
    await act(async () => { await Promise.resolve(); });
    expect(screen.getByText('Gross modeled R · -1E-7')).toBeInTheDocument();

    // Switch to Adverse OHLC (EXPIRED) to verify explicit NOT_APPLICABLE / NO_FILL.
    fireEvent.click(within(grid).getByRole('button', { name: 'Adverse OHLC' }));
    await act(async () => { await Promise.resolve(); });
    expect(screen.getByText('Gross modeled R · NOT_APPLICABLE / NO_FILL')).toBeInTheDocument();

    // Withdraw snapshot (fail-closed) and confirm individual R is completely cleared.
    mockHook.state.snapshot = null;
    mockHook.state.failure = new ConnectedFailure('EVIDENCE_UNAVAILABLE', true);
    rerender(<ConnectedEntry authentic />);
    expect(screen.queryByText('1.50R')).not.toBeInTheDocument();
    expect(screen.queryByText('-1E-7R')).not.toBeInTheDocument();
    expect(screen.queryByText(/Gross modeled R/)).not.toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('Evidence denied or unavailable (503)');
  });
});
