// Server-injected, exact LOCAL marker; no URL, query or browser storage override.
export const DEFAULT_CONNECTED_TIMING = {
  requestDeadlineMs: 15_000, renewalMs: 10_000, evidenceLeaseMs: 15_000,
} as const;
export const OWNER_LOCAL_CONNECTED_TIMING = {
  requestDeadlineMs: 120_000, renewalMs: 60 * 60_000, evidenceLeaseMs: 65 * 60_000,
} as const;
export function connectedTiming() {
  return typeof document !== 'undefined' &&
    document.documentElement.getAttribute('data-sf335-local-timing') === 'owner-private-v1'
    ? OWNER_LOCAL_CONNECTED_TIMING : DEFAULT_CONNECTED_TIMING;
}
