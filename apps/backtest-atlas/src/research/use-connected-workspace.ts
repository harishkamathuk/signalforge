import { useCallback, useEffect, useRef, useState } from 'react';
import { connectedTiming } from './connected-timing';
import { ConnectedFailure, loadConnected, type ConnectedRequest, type ConnectedSnapshot } from './connected-client';

export type RenewalScope = 'FULL';

type Result =
  | { request: ConnectedRequest; snapshot: ConnectedSnapshot; failure: null; lastValidatedAt: number }
  | { request: ConnectedRequest; snapshot: null; failure: ConnectedFailure; lastValidatedAt: null };

export function useConnectedWorkspace(initial: ConnectedRequest) {
  const [request, setRequest] = useState(initial);
  const [result, setResult] = useState<Result | null>(null);
  const [active, setActive] = useState(false);
  const [revalidating, setRevalidating] = useState(false);
  const [leaseExpired, setLeaseExpired] = useState(false);
  const [notice, setNotice] = useState('');
  const generation = useRef(0);
  const change = useCallback((next: ConnectedRequest) => {
    generation.current += 1;
    setResult(null);
    setRevalidating(false);
    setLeaseExpired(false);
    setRequest(next);
  }, []);
  const refresh = useCallback(() => {
    generation.current += 1;
    setResult(null);
    setRevalidating(false);
    setLeaseExpired(false);
    setRequest(previous => ({ ...previous }));
  }, []);

  useEffect(() => {
    const hide = () => {
      generation.current += 1;
      setActive(false);
      setRevalidating(false);
      setLeaseExpired(false);
      setResult(null);
    };
    const show = () => {
      if (document.visibilityState !== 'visible') { hide(); return; }
      if (!navigator.onLine) {
        hide();
        setNotice('Disconnected. Reconnect and refresh.');
        return;
      }
      setActive(true);
      setNotice(previous => previous === 'Disconnected. Reconnect and refresh.' ? '' : previous);
      refresh();
    };
    const offline = () => {
      hide();
      setNotice('Disconnected. Reconnect and refresh.');
    };
    document.addEventListener('visibilitychange', show);
    window.addEventListener('pagehide', hide);
    window.addEventListener('pageshow', show);
    window.addEventListener('focus', show);
    window.addEventListener('offline', offline);
    window.addEventListener('online', show);
    show();
    return () => {
      generation.current += 1;
      document.removeEventListener('visibilitychange', show);
      window.removeEventListener('pagehide', hide);
      window.removeEventListener('pageshow', show);
      window.removeEventListener('focus', show);
      window.removeEventListener('offline', offline);
      window.removeEventListener('online', show);
    };
  }, [refresh]);

  useEffect(() => {
    if (!active) return;
    const timing = connectedTiming();
    const current = ++generation.current;
    let controller: AbortController | undefined;
    let refreshTimer: number | undefined;
    let deadline: number | undefined;
    let expiry: number | undefined;
    let hasSnapshot = false;

    // One sequential renewal chain per exact selection. A pending replacement
    // cannot extend the previous snapshot's independent request-start lease.
    async function run() {
      if (generation.current !== current) return;
      const abort = new AbortController();
      controller = abort;
      const started = performance.now();
      if (hasSnapshot) setRevalidating(true);
      deadline = window.setTimeout(() => {
        if (generation.current !== current) return;
        abort.abort();
        window.clearTimeout(expiry);
        hasSnapshot = false;
        setRevalidating(false);
        setLeaseExpired(false);
        setResult({ request, snapshot: null, failure: new ConnectedFailure('DISCONNECTED'), lastValidatedAt: null });
      }, timing.requestDeadlineMs);
      try {
        const snapshot = await loadConnected(request, abort.signal);
        if (generation.current !== current || abort.signal.aborted) return;
        const remaining = timing.evidenceLeaseMs - (performance.now() - started);
        if (remaining <= 0) throw new ConnectedFailure('DISCONNECTED');
        // Lock discovery to the single registered alias before revalidation.
        if (request.study === null) {
          change({ ...request, study: snapshot.study.study_id });
          return;
        }
        window.clearTimeout(expiry);
        hasSnapshot = true;
        setRevalidating(false);
        setLeaseExpired(false);
        const validatedAt = Date.now();
        // Preserve full snapshot identity when all validated fields are
        // structurally identical, or chart identity when only non-chart
        // fields changed, never for a different selection or changed chart.
        setResult(previous => {
          const old = previous?.request === request ? previous.snapshot : null;
          if (old !== null && JSON.stringify(old) === JSON.stringify(snapshot)) {
            return { request, snapshot: old, failure: null, lastValidatedAt: validatedAt };
          }
          const stableChart = old?.chart && JSON.stringify(old.chart) === JSON.stringify(snapshot.chart);
          return {
            request,
            snapshot: stableChart && old ? { ...snapshot, chart: old.chart } : snapshot,
            failure: null,
            lastValidatedAt: validatedAt,
          };
        });
        expiry = window.setTimeout(() => {
          if (generation.current === current) {
            hasSnapshot = false;
            setRevalidating(false);
            setLeaseExpired(true);
            setResult(null);
          }
        }, Math.max(0, started + timing.evidenceLeaseMs - performance.now()));
        // Start renewal at the selected interval from initiation, not after arrival.
        // Slow successful reads renew immediately without overlapping requests.
        refreshTimer = window.setTimeout(() => { void run(); }, Math.max(0, started + timing.renewalMs - performance.now()));
      } catch (error) {
        if (generation.current !== current || abort.signal.aborted) return;
        window.clearTimeout(expiry);
        hasSnapshot = false;
        setRevalidating(false);
        setLeaseExpired(false);
        const failure = error instanceof ConnectedFailure ? error : new ConnectedFailure('DISCONNECTED');
        if (failure.code === 'STALE_CONTINUATION' && request.cursor !== null) {
          setNotice('Continuation invalidated. Returned to the first page; select a decision again.');
          change({ ...request, cursor: null, decision: null });
          return;
        }
        setResult({ request, snapshot: null, failure, lastValidatedAt: null });
      } finally {
        window.clearTimeout(deadline);
      }
    }
    void run();
    return () => {
      generation.current += 1;
      controller?.abort();
      setRevalidating(false);
      setLeaseExpired(false);
      window.clearTimeout(deadline);
      window.clearTimeout(expiry);
      window.clearTimeout(refreshTimer);
    };
  }, [request, active, change]);

  const current = result?.request === request ? result : null;
  const currentSnapshot = current?.snapshot ?? null;
  return {
    request,
    snapshot: currentSnapshot,
    failure: current?.failure ?? null,
    active,
    revalidating: currentSnapshot !== null && revalidating,
    leaseExpired: currentSnapshot === null && current?.failure == null && leaseExpired,
    lastValidatedAt: current?.lastValidatedAt ?? null,
    renewalScope: 'FULL' as RenewalScope,
    notice,
    change,
    refresh,
    setNotice,
  };
}
