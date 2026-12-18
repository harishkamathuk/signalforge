import { useCallback, useEffect, useRef, useState } from 'react';
import { connectedTiming } from './connected-timing';
import { ConnectedFailure, loadConnected, type ConnectedRequest, type ConnectedSnapshot } from './connected-client';

type Result = { request: ConnectedRequest; snapshot: ConnectedSnapshot; failure: null }
  | { request: ConnectedRequest; snapshot: null; failure: ConnectedFailure };

export function useConnectedWorkspace(initial: ConnectedRequest) {
  const [request, setRequest] = useState(initial);
  const [result, setResult] = useState<Result | null>(null);
  const [active, setActive] = useState(false);
  const [notice, setNotice] = useState('');
  const generation = useRef(0);
  const change = useCallback((next: ConnectedRequest) => {
    generation.current += 1;
    setResult(null);
    setRequest(next);
  }, []);
  const refresh = useCallback(() => {
    generation.current += 1;
    setResult(null);
    setRequest(previous => ({ ...previous }));
  }, []);

  useEffect(() => {
    const hide = () => {
      generation.current += 1;
      setActive(false);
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

    // One sequential renewal chain per exact selection. A pending replacement
    // cannot extend the previous snapshot's independent request-start lease.
    async function run() {
      if (generation.current !== current) return;
      const abort = new AbortController();
      controller = abort;
      const started = performance.now();
      deadline = window.setTimeout(() => {
        if (generation.current !== current) return;
        abort.abort();
        window.clearTimeout(expiry);
        setResult({ request, snapshot: null, failure: new ConnectedFailure('DISCONNECTED') });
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
        // Preserve chart identity only for identical validated chart
        // content, never for a different selection or a changed chart.
        setResult(previous => {
          const old = previous?.request === request ? previous.snapshot : null;
          const stable = old?.chart && JSON.stringify(old.chart) === JSON.stringify(snapshot.chart);
          return { request, snapshot: stable && old ? { ...snapshot, chart: old.chart } : snapshot, failure: null };
        });
        expiry = window.setTimeout(() => {
          if (generation.current === current) setResult(null);
        }, Math.max(0, started + timing.evidenceLeaseMs - performance.now()));
        // Start renewal at the selected interval from initiation, not after arrival.
        // Slow successful reads renew immediately without overlapping requests.
        refreshTimer = window.setTimeout(() => { void run(); }, Math.max(0, started + timing.renewalMs - performance.now()));
      } catch (error) {
        if (generation.current !== current || abort.signal.aborted) return;
        window.clearTimeout(expiry);
        const failure = error instanceof ConnectedFailure ? error : new ConnectedFailure('DISCONNECTED');
        if (failure.code === 'STALE_CONTINUATION' && request.cursor !== null) {
          setNotice('Continuation invalidated. Returned to the first page; select a decision again.');
          change({ ...request, cursor: null, decision: null });
          return;
        }
        setResult({ request, snapshot: null, failure });
      } finally {
        window.clearTimeout(deadline);
      }
    }
    void run();
    return () => {
      generation.current += 1;
      controller?.abort();
      window.clearTimeout(deadline);
      window.clearTimeout(expiry);
      window.clearTimeout(refreshTimer);
    };
  }, [request, active, change]);

  const current = result?.request === request ? result : null;
  return { request, snapshot: current?.snapshot ?? null, failure: current?.failure ?? null,
    active, notice, change, refresh, setNotice };
}
