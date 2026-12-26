import { act, cleanup, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ConnectedFailure, loadConnected, type ConnectedRequest, type ConnectedSnapshot } from '@/research/connected-client';
import { useConnectedWorkspace } from '@/research/use-connected-workspace';

vi.mock('@/research/connected-client', async importOriginal => ({
  ...await importOriginal<typeof import('@/research/connected-client')>(),
  loadConnected: vi.fn(),
}));

const request: ConnectedRequest = {
  study: 'fixture-study', decision: null, query: 'sort=newest&limit=50', cursor: null,
};

// Only the scheduling boundary is mocked here. The populated production
// PostgreSQL/browser probe separately proves real inventory and detail clearing.
const snapshot: ConnectedSnapshot = {
  study: {
    study_id: 'fixture-study', is_start: '2025-10-31T00:00:00+00:00',
    is_end: '2026-07-01T00:00:00+00:00', unique_actionable: 0,
    strategy_id: null, strategy_version: null,
    scenarios: [], metadata_availability: { status: 'UNAVAILABLE', reason_code: 'NOT_PERSISTED' },
  },
  inventory: {
    schema: 'sf335-research-inventory-v1', window: 'IS', execution_valid: false,
    certainty: 'SCENARIO_CONDITIONED', unique_actionable: 0,
    lifecycle_candidates_not_chart_qualified: 0, exact_split_decisions: 0, scenarios: [],
  },
  page: {
    schema: 'sf-research-api-v1', data_mode: 'FICTIONAL', execution_valid: false,
    certainty: 'SCENARIO_CONDITIONED', window: 'IS', study_id: 'fixture-study',
    decisions: [], total: 0, offset: 0, limit: 50, has_more: false,
    next_offset: null, continuation: null,
  },
  detail: null, chart: null,
};

function heldResponse() {
  let resolveSnapshot: ((value: ConnectedSnapshot) => void) | undefined;
  const promise = new Promise<ConnectedSnapshot>(resolve => {
    resolveSnapshot = resolve;
  });
  return { promise, release: () => {
    if (!resolveSnapshot) throw new Error('Response not initialized');
    resolveSnapshot(snapshot);
  } };
}

async function advance(ms: number) {
  await act(async () => { await vi.advanceTimersByTimeAsync(ms); });
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'performance'] });
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible');
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true);
  vi.mocked(loadConnected).mockReset();
  document.documentElement.removeAttribute('data-sf335-local-timing');
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe('connected active-browser freshness', () => {
  it('retains only the original lease during automatic renewal, times out and ignores a late response', async () => {
    const held = heldResponse();
    const load = vi.mocked(loadConnected);
    load.mockResolvedValueOnce(snapshot).mockReturnValueOnce(held.promise);
    const { result } = renderHook(() => useConnectedWorkspace(request));
    await advance(0);
    expect(result.current.snapshot).toBe(snapshot);
    expect(load).toHaveBeenCalledTimes(1);
    await advance(9999);
    expect(result.current.snapshot).toBe(snapshot);
    await advance(1);
    expect(load).toHaveBeenCalledTimes(2);
    expect(result.current.snapshot).toBe(snapshot);
    await advance(4999);
    expect(result.current.snapshot).toBe(snapshot);
    await advance(1);
    expect(result.current.snapshot).toBeNull();
    const signal = load.mock.calls[1]?.[1];
    expect(signal?.aborted).toBe(false);
    await advance(9999);
    expect(result.current.snapshot).toBeNull();
    expect(result.current.failure).toBeNull();
    await advance(1);
    expect(signal?.aborted).toBe(true);
    expect(result.current.failure?.code).toBe('DISCONNECTED');
    await act(async () => { held.release(); await held.promise; });
    expect(result.current.snapshot).toBeNull();
    expect(result.current.failure?.code).toBe('DISCONNECTED');
    expect(load).toHaveBeenCalledTimes(2);
  });

  it('caps the display lease from request initiation even if the first response arrives late', async () => {
    const first = heldResponse();
    const next = heldResponse();
    const load = vi.mocked(loadConnected);
    load.mockReturnValueOnce(first.promise).mockReturnValueOnce(next.promise);
    const { result } = renderHook(() => useConnectedWorkspace(request));
    await advance(14000);
    expect(result.current.snapshot).toBeNull();
    await act(async () => { first.release(); await first.promise; });
    expect(result.current.snapshot).toBe(snapshot);
    await advance(999);
    expect(result.current.snapshot).toBe(snapshot);
    expect(load).toHaveBeenCalledTimes(2);
    await advance(1);
    expect(load).toHaveBeenCalledTimes(2);
    expect(result.current.snapshot).toBeNull();
  });
});

it('cancels an obsolete selection and clears a published chart on disconnect', async () => {
  const held = heldResponse();
  const selected: ConnectedSnapshot = { ...snapshot, chart: { status: 'UNAVAILABLE', reason_code: 'NOT_PERSISTED' } };
  const load = vi.mocked(loadConnected);
  load.mockReturnValueOnce(held.promise).mockResolvedValueOnce(selected);
  const { result } = renderHook(() => useConnectedWorkspace(request));
  await advance(0);
  act(() => result.current.change({ ...request, decision: '2026-01-01T00:05:00+00:00' }));
  await advance(0);
  expect(load.mock.calls[0]?.[1].aborted).toBe(true);
  expect(result.current.snapshot).toBe(selected);
  await act(async () => { held.release(); await held.promise; });
  expect(result.current.snapshot).toBe(selected);
  act(() => { window.dispatchEvent(new Event('offline')); });
  expect(result.current.snapshot).toBeNull();
  expect(result.current.revalidating).toBe(false);
  expect(result.current.lastValidatedAt).toBeNull();
  expect(load.mock.calls[1]?.[1].aborted).toBe(true);
});

it('renews repeatedly without replacing unchanged chart identity or extending a pending lease', async () => {
  const selected: ConnectedSnapshot = { ...snapshot, chart: { status: 'UNAVAILABLE', reason_code: 'NOT_PERSISTED' } };
  const fresh = structuredClone(selected);
  const pending = heldResponse();
  const load = vi.mocked(loadConnected);
  load.mockResolvedValueOnce(selected).mockResolvedValueOnce(fresh)
    .mockResolvedValueOnce(structuredClone(selected)).mockReturnValueOnce(pending.promise);
  const { result } = renderHook(() => useConnectedWorkspace(request));
  await advance(0);
  const initialChart = result.current.snapshot?.chart;
  await advance(10000);
  expect(result.current.snapshot?.chart).toBe(initialChart);
  await advance(10000);
  expect(result.current.snapshot?.chart).toBe(initialChart);
  await advance(10000);
  expect(load).toHaveBeenCalledTimes(4);
  expect(result.current.snapshot?.chart).toBe(initialChart);
  await advance(5000);
  expect(result.current.snapshot).toBeNull();
  await act(async () => { pending.release(); await pending.promise; });
  expect(result.current.snapshot).toBe(snapshot);
  expect(result.current.snapshot?.chart).toBeNull();
});

it('clears validated evidence immediately on a denied automatic renewal', async () => {
  const load = vi.mocked(loadConnected);
  load.mockResolvedValueOnce(snapshot).mockRejectedValueOnce(new ConnectedFailure('EVIDENCE_UNAVAILABLE', true));
  const { result } = renderHook(() => useConnectedWorkspace(request));
  await advance(0);
  expect(result.current.snapshot).toBe(snapshot);
  await advance(10000);
  expect(result.current.snapshot).toBeNull();
  expect(result.current.failure?.code).toBe('EVIDENCE_UNAVAILABLE');
  await advance(20000);
  expect(load).toHaveBeenCalledTimes(2);
});

it('focus, hide, offline and reconnect invalidate previous renewal generations', async () => {
  const held = heldResponse();
  const focused = heldResponse();
  const load = vi.mocked(loadConnected);
  load.mockResolvedValueOnce(snapshot).mockReturnValueOnce(held.promise)
    .mockReturnValueOnce(focused.promise).mockResolvedValueOnce(snapshot);
  const { result } = renderHook(() => useConnectedWorkspace(request));
  await advance(0);
  await advance(10000);
  expect(result.current.snapshot).toBe(snapshot);
  act(() => { window.dispatchEvent(new Event('focus')); });
  await advance(0);
  expect(result.current.snapshot).toBeNull();
  expect(result.current.revalidating).toBe(false);
  expect(result.current.lastValidatedAt).toBeNull();
  expect(load.mock.calls[1]?.[1].aborted).toBe(true);
  expect(load).toHaveBeenCalledTimes(3);
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
  act(() => { document.dispatchEvent(new Event('visibilitychange')); });
  expect(load.mock.calls[2]?.[1].aborted).toBe(true);
  expect(result.current.revalidating).toBe(false);
  expect(result.current.lastValidatedAt).toBeNull();
  await act(async () => { held.release(); focused.release(); await Promise.all([held.promise, focused.promise]); });
  expect(result.current.snapshot).toBeNull();
  expect(result.current.lastValidatedAt).toBeNull();
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible');
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false);
  act(() => { window.dispatchEvent(new Event('offline')); });
  expect(result.current.active).toBe(false);
  expect(result.current.revalidating).toBe(false);
  expect(result.current.lastValidatedAt).toBeNull();
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true);
  act(() => { window.dispatchEvent(new Event('online')); });
  await advance(0);
  expect(result.current.snapshot).toBe(snapshot);
  expect(result.current.lastValidatedAt).not.toBeNull();
  expect(load).toHaveBeenCalledTimes(4);
});

it('selection change cancels an automatic renewal and never restores its old chart', async () => {
  const held = heldResponse();
  const first: ConnectedSnapshot = { ...snapshot, chart: { status: 'UNAVAILABLE', reason_code: 'NOT_PERSISTED' } };
  const second: ConnectedSnapshot = { ...snapshot, chart: { status: 'UNAVAILABLE', reason_code: 'UNSUPPORTED' } };
  const load = vi.mocked(loadConnected);
  load.mockResolvedValueOnce(first).mockReturnValueOnce(held.promise).mockResolvedValueOnce(second);
  const { result } = renderHook(() => useConnectedWorkspace(request));
  await advance(0);
  await advance(10000);
  act(() => result.current.change({ ...request, decision: '2026-01-01T00:10:00+00:00' }));
  await advance(0);
  expect(load.mock.calls[1]?.[1].aborted).toBe(true);
  expect(result.current.snapshot).toBe(second);
  await act(async () => { held.release(); await held.promise; });
  expect(result.current.snapshot).toBe(second);
});

describe('SF391 owner-private LOCAL timing exception', () => {
  beforeEach(() => {
    document.documentElement.setAttribute('data-sf335-local-timing', 'owner-private-v1');
  });

  it('accepts retrieval after 15 seconds and begins automatic renewal only at 60 minutes', async () => {
    const held = heldResponse();
    const load = vi.mocked(loadConnected).mockReturnValueOnce(held.promise);
    const { result } = renderHook(() => useConnectedWorkspace(request));
    await advance(20_000);
    expect(result.current.snapshot).toBeNull();
    expect(load.mock.calls[0]?.[1].aborted).toBe(false);
    await act(async () => { held.release(); await held.promise; });
    expect(result.current.snapshot).toBe(snapshot);
    await advance(3_579_999);
    expect(load).toHaveBeenCalledTimes(1);
    expect(result.current.snapshot).toBe(snapshot);
    await advance(1);
    expect(load).toHaveBeenCalledTimes(2);
  });

  it('aborts at the independent 120-second deadline and ignores late results', async () => {
    const held = heldResponse();
    const load = vi.mocked(loadConnected).mockReturnValueOnce(held.promise);
    const { result } = renderHook(() => useConnectedWorkspace(request));
    await advance(119_999);
    expect(load.mock.calls[0]?.[1].aborted).toBe(false);
    await advance(1);
    expect(load.mock.calls[0]?.[1].aborted).toBe(true);
    expect(result.current.failure?.code).toBe('DISCONNECTED');
    await act(async () => { held.release(); await held.promise; });
    expect(result.current.snapshot).toBeNull();
  });

  it('replaces the initial lease with a successful renewal at 60 minutes', async () => {
    const pending = heldResponse();
    const load = vi.mocked(loadConnected)
      .mockResolvedValueOnce(snapshot).mockResolvedValueOnce(structuredClone(snapshot))
      .mockReturnValueOnce(pending.promise);
    const { result } = renderHook(() => useConnectedWorkspace(request));
    await advance(0);
    await advance(3_600_000);
    expect(load).toHaveBeenCalledTimes(2);
    expect(result.current.snapshot).not.toBeNull();
    // The original 65-minute expiry is canceled only after full validation.
    await advance(300_000);
    expect(result.current.snapshot).not.toBeNull();
    await advance(3_300_000);
    expect(load).toHaveBeenCalledTimes(3);
    await advance(120_000);
    expect(result.current.snapshot).toBeNull();
    expect(result.current.failure?.code).toBe('DISCONNECTED');
  });

  it('clears on selection supersession and observed denial without resurrecting late results', async () => {
    const held = heldResponse();
    const load = vi.mocked(loadConnected)
      .mockResolvedValueOnce(snapshot).mockReturnValueOnce(held.promise)
      .mockRejectedValueOnce(new ConnectedFailure('EVIDENCE_UNAVAILABLE', true));
    const { result } = renderHook(() => useConnectedWorkspace(request));
    await advance(0);
    await advance(3_600_000);
    expect(result.current.snapshot).toBe(snapshot);
    act(() => result.current.change({ ...request, decision: '2026-01-01T00:05:00+00:00' }));
    await advance(0);
    expect(load.mock.calls[1]?.[1].aborted).toBe(true);
    expect(result.current.snapshot).toBeNull();
    expect(result.current.failure?.code).toBe('EVIDENCE_UNAVAILABLE');
    await act(async () => { held.release(); await held.promise; });
    expect(result.current.snapshot).toBeNull();
  });

  it('rejects arbitrary browser timing markers and restores 10s/15s defaults', async () => {
    document.documentElement.setAttribute('data-sf335-local-timing', '120000');
    const held = heldResponse();
    const load = vi.mocked(loadConnected)
      .mockResolvedValueOnce(snapshot).mockReturnValueOnce(held.promise);
    const { result } = renderHook(() => useConnectedWorkspace(request));
    await advance(0);
    await advance(10_000);
    expect(load).toHaveBeenCalledTimes(2);
    await advance(5_000);
    expect(result.current.snapshot).toBeNull();
  });
});

describe('SF-393 non-disruptive snapshot identity and validation status fields', () => {
  it('preserves full ConnectedSnapshot identity across >=3 identical renewals and updates lastValidatedAt', async () => {
    const selected: ConnectedSnapshot = { ...snapshot, chart: { status: 'UNAVAILABLE', reason_code: 'NOT_PERSISTED' } };
    const load = vi.mocked(loadConnected)
      .mockResolvedValueOnce(selected)
      .mockResolvedValueOnce(structuredClone(selected))
      .mockResolvedValueOnce(structuredClone(selected))
      .mockResolvedValueOnce(structuredClone(selected));
    const { result } = renderHook(() => useConnectedWorkspace(request));
    expect(result.current.renewalScope).toBe('FULL');
    expect(result.current.revalidating).toBe(false);
    expect(result.current.lastValidatedAt).toBeNull();

    await advance(0);
    const initialSnapshot = result.current.snapshot;
    const firstValidatedAt = result.current.lastValidatedAt;
    expect(initialSnapshot).toBe(selected);
    expect(typeof firstValidatedAt).toBe('number');
    expect(result.current.revalidating).toBe(false);

    for (let cycle = 0; cycle < 3; cycle++) {
      await advance(10_000);
      expect(result.current.snapshot).toBe(initialSnapshot);
      expect(result.current.revalidating).toBe(false);
      expect(typeof result.current.lastValidatedAt).toBe('number');
      expect(result.current.lastValidatedAt!).toBeGreaterThanOrEqual(firstValidatedAt!);
    }
    expect(load).toHaveBeenCalledTimes(4);
  });

  it('replaces snapshot atomically when any non-chart field changes while preserving unchanged chart identity', async () => {
    const selected: ConnectedSnapshot = { ...snapshot, chart: { status: 'UNAVAILABLE', reason_code: 'NOT_PERSISTED' } };
    const updated: ConnectedSnapshot = {
      ...structuredClone(selected),
      page: { ...structuredClone(selected.page), total: 1 },
    };
    vi.mocked(loadConnected).mockResolvedValueOnce(selected).mockResolvedValueOnce(updated);
    const { result } = renderHook(() => useConnectedWorkspace(request));
    await advance(0);
    const initialSnapshot = result.current.snapshot;
    const initialChart = result.current.snapshot?.chart;
    await advance(10_000);
    expect(result.current.snapshot).not.toBe(initialSnapshot);
    expect(result.current.snapshot?.page.total).toBe(1);
    expect(result.current.snapshot?.chart).toBe(initialChart);
  });

  it('tracks revalidating and clears lastValidatedAt fail-closed on expiry, denial and selection change', async () => {
    const pending = heldResponse();
    const pendingSelection = heldResponse();
    const load = vi.mocked(loadConnected)
      .mockResolvedValueOnce(snapshot)
      .mockReturnValueOnce(pending.promise)
      .mockResolvedValueOnce(structuredClone(snapshot))
      .mockReturnValueOnce(pendingSelection.promise)
      .mockResolvedValueOnce(structuredClone(snapshot))
      .mockRejectedValueOnce(new ConnectedFailure('EVIDENCE_UNAVAILABLE', true));
    const { result } = renderHook(() => useConnectedWorkspace(request));
    // Initial load is not background revalidation.
    expect(result.current.revalidating).toBe(false);
    await advance(0);
    expect(result.current.snapshot).toBe(snapshot);
    expect(result.current.revalidating).toBe(false);
    expect(result.current.lastValidatedAt).not.toBeNull();

    // Background renewal starts at 10s: revalidating becomes true while in-lease snapshot remains.
    await advance(10_000);
    expect(result.current.snapshot).toBe(snapshot);
    expect(result.current.revalidating).toBe(true);
    expect(result.current.leaseExpired).toBe(false);
    expect(result.current.lastValidatedAt).not.toBeNull();

    // Exceeding the 5s replacement margin (15s lease expiry) clears snapshot, sets leaseExpired and clears lastValidatedAt.
    await advance(5_000);
    expect(result.current.snapshot).toBeNull();
    expect(result.current.revalidating).toBe(false);
    expect(result.current.leaseExpired).toBe(true);
    expect(result.current.lastValidatedAt).toBeNull();

    // Manual refresh recovers and clears leaseExpired; selection change immediately clears status fields.
    act(() => result.current.refresh());
    expect(result.current.leaseExpired).toBe(false);
    await advance(0);
    expect(result.current.snapshot).not.toBeNull();
    expect(result.current.leaseExpired).toBe(false);
    expect(result.current.lastValidatedAt).not.toBeNull();
    act(() => result.current.change({ ...request, decision: '2026-01-01T00:05:00+00:00' }));
    expect(result.current.snapshot).toBeNull();
    expect(result.current.revalidating).toBe(false);
    expect(result.current.leaseExpired).toBe(false);
    expect(result.current.lastValidatedAt).toBeNull();

    // Recover and confirm denied automatic renewal clears immediately.
    act(() => result.current.refresh());
    await advance(0);
    expect(result.current.snapshot).not.toBeNull();
    expect(result.current.lastValidatedAt).not.toBeNull();
    await advance(10_000);
    expect(result.current.snapshot).toBeNull();
    expect(result.current.revalidating).toBe(false);
    expect(result.current.lastValidatedAt).toBeNull();
    expect(result.current.failure?.code).toBe('EVIDENCE_UNAVAILABLE');
    expect(load).toHaveBeenCalledTimes(6);
  });
});
