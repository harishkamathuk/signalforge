import type { ConnectedFailure, ConnectedSnapshot } from '@/research/connected-client';
import type { RenewalScope } from '@/research/use-connected-workspace';

export type AssuranceTone = 'green' | 'amber' | 'red' | 'neutral';
export type AssuranceKind = 'access' | 'data';

export interface AssuranceInput {
  snapshot: ConnectedSnapshot | null;
  failure: ConnectedFailure | null;
  active: boolean;
  revalidating: boolean;
  leaseExpired: boolean;
  lastValidatedAt: number | null;
  renewalScope: RenewalScope;
  selectedDecision: string | null;
}

export interface AssuranceState {
  tone: AssuranceTone;
  label: string;
  explanation: string;
}

function formatUtcTimestamp(epochMs: number): string {
  if (!Number.isFinite(epochMs)) return 'Not currently verified';
  return new Date(epochMs).toISOString().replace('T', ' ').replace(/\.\d{3}Z$/, ' UTC');
}

// Only use facts exposed by the existing validated client. In particular,
// EVIDENCE_UNAVAILABLE is opaque: it cannot distinguish access revocation from
// evidence invalidation and must not be interpreted as either one alone.
export function classifyAssurance(kind: AssuranceKind, input: AssuranceInput): AssuranceState {
  const { snapshot, failure, active, revalidating, leaseExpired } = input;
  if (failure) {
    if (failure.code === 'EVIDENCE_UNAVAILABLE') {
      return {
        tone: 'red',
        label: 'Unavailable',
        explanation: 'EVIDENCE_UNAVAILABLE (503): the backend does not distinguish access revocation from evidence invalidation. Evidence is withdrawn.',
      };
    }
    if (kind === 'access') {
      if (['TRANSPORT_DENIED', 'NOT_CONFIGURED', 'DISCONNECTED'].includes(failure.code)) {
        return { tone: 'red', label: 'Unavailable', explanation: 'Connection or mediated access is not established: ' + failure.code + '.' };
      }
      return { tone: 'neutral', label: 'Unverified', explanation: 'Access cannot be confirmed after ' + failure.code + '. No independent authority result is available.' };
    }
    if (['TRANSPORT_DENIED', 'NOT_CONFIGURED'].includes(failure.code)) {
      return { tone: 'neutral', label: 'Not checked', explanation: 'Evidence cannot be verified because mediated access is unavailable: ' + failure.code + '.' };
    }
    return { tone: 'red', label: 'Unavailable', explanation: 'Validated evidence is withdrawn: ' + failure.code + '.' };
  }
  if (!active) {
    return { tone: 'neutral', label: 'Inactive', explanation: 'No active visible connected session is verified.' };
  }
  if (leaseExpired) {
    return kind === 'data'
      ? {
          tone: 'red',
          label: 'Expired',
          explanation: 'Evidence lease expired without a completed renewal. Evidence is withdrawn.',
        }
      : {
          tone: 'neutral',
          label: 'Unverified',
          explanation: 'Evidence lease expired before renewal completed; access authority is not currently verified.',
        };
  }
  if (!snapshot || typeof input.lastValidatedAt !== 'number' || !Number.isFinite(input.lastValidatedAt)) {
    return { tone: 'neutral', label: 'Checking', explanation: 'Initial full validation has not completed.' };
  }
  if (revalidating) {
    return { tone: 'amber', label: 'Checking', explanation: 'Full background renewal in progress; the previously validated snapshot remains within its active lease.' };
  }
  return kind === 'access'
    ? { tone: 'green', label: 'Verified', explanation: 'Readiness and authenticated mediated access succeeded in the completed full validation chain.' }
    : { tone: 'green', label: 'Verified', explanation: 'Current snapshot and capability response passed the full client validation chain within the active lease.' };
}

const tones: Record<AssuranceTone, string> = {
  green: 'bg-emerald-500',
  amber: 'bg-amber-500',
  red: 'bg-red-500',
  neutral: 'bg-slate-400',
};

function AssuranceIndicator({ kind, input }: { kind: AssuranceKind; input: AssuranceInput }) {
  const state = classifyAssurance(kind, input);
  const title = kind === 'access' ? 'Access authority' : 'Data validity';
  const lastChecked = input.snapshot && typeof input.lastValidatedAt === 'number' && Number.isFinite(input.lastValidatedAt) && input.active
    ? formatUtcTimestamp(input.lastValidatedAt)
    : 'Not currently verified';
  const selected = input.snapshot && input.selectedDecision !== null;
  const scope = input.snapshot
    ? selected
      ? 'FULL — current snapshot, capability, selected decision and selected chart response checked.'
      : 'FULL — current snapshot and capability checked; no selected chart checked.'
    : 'No current verified snapshot.';
  return (
    <details className="group relative text-[11px]" data-assurance={kind} data-tone={state.tone}>
      <summary
        className="flex cursor-pointer list-none items-center gap-1.5 rounded border bg-background px-2 py-1 text-muted-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden"
        aria-label={title + ': ' + state.label}
      >
        <span aria-hidden="true" className={'size-2 shrink-0 rounded-full ' + tones[state.tone]} />
        <span className="font-medium">{title}</span>
        <span>{state.label}</span>
        <span aria-hidden="true" className="text-[10px]">▾</span>
      </summary>
      <div
        className="absolute right-0 top-full z-50 mt-1 w-72 max-w-[calc(100vw-2rem)] rounded border bg-background p-3 text-foreground shadow-lg"
        aria-label={title + ' validation details'}
      >
        <p className="font-semibold">{title}: {state.label}</p>
        <p className="mt-1">{state.explanation}</p>
        <p className="mt-2">Last check: {lastChecked}</p>
        <p className="mt-1">Verification scope: {input.renewalScope === 'FULL' ? scope : 'Unknown scope.'}</p>
        {kind === 'data' && (
          <p className="mt-2 text-muted-foreground">
            Capability status does not certify full-population child integrity. This is not scientific or execution validity.
          </p>
        )}
      </div>
    </details>
  );
}

export function ConnectedAssurance({ input }: { input: AssuranceInput }) {
  return (
    <div aria-label="Connected session assurance" className="flex flex-wrap items-center gap-2">
      <AssuranceIndicator kind="data" input={input} />
      <AssuranceIndicator kind="access" input={input} />
    </div>
  );
}
