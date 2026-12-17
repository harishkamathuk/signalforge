import { act, cleanup, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { loadConnected, type ConnectedRequest, type ConnectedSnapshot } from '@/research/connected-client';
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
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe('connected active-browser freshness', () => {
  it('automatically revalidates, clears the old snapshot, times out and ignores a late response', async () => {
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
    expect(result.current.snapshot).toBeNull();
    const signal = load.mock.calls[1]?.[1];
    expect(signal?.aborted).toBe(false);
    await advance(14999);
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
  expect(load.mock.calls[1]?.[1].aborted).toBe(true);
});
