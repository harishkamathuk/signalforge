import { useCallback, useEffect, useRef, useState } from 'react';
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
    const current = ++generation.current;
    const controller = new AbortController();
    const started = performance.now();
    let refreshTimer: number | undefined;
    // Bound the active-browser lease from the first request, not its arrival.
    // The backend remains authoritative on every call. Suspended browsers and
    // already delivered pixels cannot be retroactively revoked.
    const deadline = window.setTimeout(() => {
      if (generation.current !== current) return;
      generation.current += 1;
      controller.abort();
      setResult({ request, snapshot: null, failure: new ConnectedFailure('DISCONNECTED') });
    }, 15000);
    async function run() {
      try {
        const snapshot = await loadConnected(request, controller.signal);
        if (generation.current !== current || controller.signal.aborted) return;
        const remaining = 15000 - (performance.now() - started);
        if (remaining <= 0) throw new ConnectedFailure('DISCONNECTED');
        // Discovery may select the single registered study once. Lock that
        // exact alias before later revalidation so a changed service cannot
        // silently substitute a different study.
        if (request.study === null) {
          change({ ...request, study: snapshot.study.study_id });
          return;
        }
        setResult({ request, snapshot, failure: null });
        refreshTimer = window.setTimeout(refresh, Math.min(10000, remaining));
      } catch (error) {
        if (generation.current !== current || controller.signal.aborted) return;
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
      controller.abort();
      window.clearTimeout(deadline);
      if (refreshTimer !== undefined) window.clearTimeout(refreshTimer);
    };
  }, [request, active, refresh, change]);

  const current = result?.request === request ? result : null;
  return { request, snapshot: current?.snapshot ?? null, failure: current?.failure ?? null,
    active, notice, change, refresh, setNotice };
}
