import { useEffect, useState, type FormEvent } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  GitCompareArrows,
  Search,
  SlidersHorizontal,
  X,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { toneBar, toneText } from '../explorer/tone';
import { ConnectedChart } from './ConnectedChart';
import { ConnectedShell, type ConnectedView } from './ConnectedShell';
import {
  ConnectedDiagnostics,
  ConnectedOverview,
  ConnectedScenarioAnalysis,
  ConnectedStudies,
} from './ConnectedSupportingPages';
import {
  categories,
  laneLabel,
  paths,
  profiles,
  type Category,
  type Decision,
} from '@/research/connected-contract';
import { ConnectedFailure, type ConnectedRequest, type ConnectedSnapshot, type FailureCode } from '@/research/connected-client';
import { useConnectedWorkspace } from '@/research/use-connected-workspace';
import { cn } from '@/lib/utils';

const defaultQuery = 'sort=newest&limit=50';
const labels: Record<FailureCode, string> = {
  INVALID_QUERY: 'Invalid or unsupported query. No data is displayed.',
  EVIDENCE_UNAVAILABLE: 'Evidence denied or unavailable (503): the backend does not distinguish access revocation from evidence invalidation. No data is displayed.',
  TRANSPORT_DENIED: 'Transport or access denied (403/405). The specific rejection reason is not available. No data is displayed.',
  DISCONNECTED: 'Disconnected or response deadline exceeded. No data is displayed.',
  NOT_CONFIGURED: 'Connected fictional server is not configured.',
  INVALID_RESPONSE: 'Invalid or incompatible backend response. No data is displayed.',
  INVALID_SELECTION: 'Invalid or unknown explicit study or decision. No data is displayed.',
  STALE_CONTINUATION: 'Continuation invalidated. Returned to the first page.',
};
const leaseExpiredLabel = 'Evidence lease expired without a completed renewal. Protected evidence is withheld until revalidation succeeds.';
const control = 'h-8 w-full min-w-0 rounded border bg-background px-2 text-xs';

type Tone = 'positive' | 'negative' | 'pending' | 'neutral';

function categoryTone(category: Category): Tone {
  if (category === 'TARGET') return 'positive';
  if (category === 'STOP') return 'negative';
  if (category === 'EXPIRED' || category === 'CENSORED') return 'pending';
  return 'neutral';
}

function categoryPill(category: Category): string {
  switch (category) {
    case 'TARGET': return 'TGT';
    case 'STOP': return 'STP';
    case 'EXPIRED': return 'EXP';
    case 'BLOCKED': return 'BLK';
    case 'CENSORED': return 'CNS';
    case 'UNSUPPORTED': return 'UNS';
  }
}

export function ConnectedEntry({ authentic }: { authentic: boolean }) {
  const [initial, setInitial] = useState<ConnectedRequest | null>(null);
  const [invalid, setInvalid] = useState(false);
  const [view, setView] = useState<ConnectedView>('decisions');

  useEffect(() => {
    // Read literal browser URL parameters, not fixture URL coercion/fallbacks.
    const q = new URLSearchParams(window.location.search);
    const keys = [...q.keys()];
    if (q.get('mode') !== (authentic ? 'connected-authentic' : 'connected-fictional') || new Set(keys).size !== keys.length
        || keys.some(k => !['mode', 'study', 'decision'].includes(k))) {
      setInvalid(true);
      return;
    }
    setInitial({ mode: authentic ? 'AUTHENTIC' : 'FICTIONAL', study: q.get('study'), decision: q.get('decision'), query: defaultQuery, cursor: null });
  }, [authentic]);

  if (invalid) {
    return (
      <ConnectedShell
        authentic={authentic}
        view={view}
        onView={setView}
        snapshot={null}
        assurance={{ snapshot: null, failure: new ConnectedFailure('INVALID_SELECTION'), active: false,
          revalidating: false, leaseExpired: false, lastValidatedAt: null, renewalScope: 'FULL', selectedDecision: null }}
        active={false}
      >
        <main className="p-6"><p role="alert" className="text-sm text-negative">Invalid connected selection.</p></main>
      </ConnectedShell>
    );
  }
  if (!initial) {
    return (
      <ConnectedShell
        authentic={authentic}
        view={view}
        onView={setView}
        snapshot={null}
        active={false}
      >
        <main className="p-6"><p role="status" className="text-sm text-muted-foreground">Connecting…</p></main>
      </ConnectedShell>
    );
  }
  return <ConnectedWorkspace initial={initial} />;
}

function ConnectedWorkspace({ initial }: { initial: ConnectedRequest }) {
  const { request, snapshot, failure, active, revalidating, leaseExpired, lastValidatedAt, renewalScope,
    notice, change, refresh, setNotice } = useConnectedWorkspace(initial);
  const [view, setView] = useState<ConnectedView>('decisions');
  const [search, setSearch] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [category, setCategory] = useState('all');
  const [path, setPath] = useState('BTC_OHLC_PATH_V1');
  const [profile, setProfile] = useState('REFERENCE_RAW');
  const [sort, setSort] = useState('newest');
  const [limit, setLimit] = useState('50');

  const authentic = initial.mode === 'AUTHENTIC';
  const statusText = snapshot
    ? 'Transport ready · Evidence ready'
    : failure
      ? (failure.transportReady ? 'Transport was ready · Evidence not available' : 'Transport not established')
      : leaseExpired
        ? 'Evidence lease expired · Evidence withheld'
        : active ? 'Revalidating…' : 'Disconnected or inactive';

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const q = new URLSearchParams({ sort, limit });
    if (search !== '') q.set('search', search);
    if (from !== '') q.set('from', from);
    if (to !== '') q.set('to', to);
    if (category !== 'all') {
      q.set('path', path);
      q.set('profile', profile);
      q.set('category', category);
    }
    setNotice('');
    change({ ...request, query: q.toString(), cursor: null, decision: null });
  }

  function clearFilters() {
    setSearch('');
    setFrom('');
    setTo('');
    setCategory('all');
    setPath('BTC_OHLC_PATH_V1');
    setProfile('REFERENCE_RAW');
    setSort('newest');
    setLimit('50');
    setNotice('');
    change({ ...request, query: defaultQuery, cursor: null, decision: null });
  }

  function select(id: string) {
    setNotice('');
    change({ ...request, decision: id });
  }

  function inspectFromSupporting(id: string) {
    setView('decisions');
    select(id);
  }

  function nextPage() {
    if (snapshot?.page.next_offset == null || snapshot.page.continuation === null) return;
    setNotice('');
    change({
      ...request,
      decision: null,
      cursor: { offset: snapshot.page.next_offset, continuation: snapshot.page.continuation },
    });
  }

  function firstPage() {
    setNotice('');
    change({ ...request, cursor: null, decision: null });
  }

  function resetSelection() {
    setNotice('');
    change({ ...request, study: null, decision: null, cursor: null });
  }

  const hasActiveFilter = Boolean(search || from || to || category !== 'all' || sort !== 'newest' || limit !== '50');
  const selectedId = snapshot?.detail?.decision.decision_id ?? '';
  const pageDecisions = snapshot?.page.decisions ?? [];
  const position = pageDecisions.findIndex(d => d.decision_id === selectedId);
  const stepDecision = (delta: number) => {
    const next = pageDecisions[position + delta];
    if (next) select(next.decision_id);
  };

  return (
    <ConnectedShell
      authentic={authentic}
      view={view}
      onView={setView}
      snapshot={snapshot}
      assurance={{ snapshot, failure, active, revalidating, leaseExpired, lastValidatedAt, renewalScope,
        selectedDecision: request.decision }}
      active={active}
      onRefresh={refresh}
      onResetSelection={resetSelection}
    >
      {(notice || failure || leaseExpired) && (
        <div className="border-b bg-sidebar px-5 py-3 lg:px-7">
          {notice && <p className="text-xs text-pending" role="status">{notice}</p>}
          {failure && (
            <p className="text-xs font-medium text-negative" role="alert">
              {authentic && failure.code === 'NOT_CONFIGURED'
                ? 'Research server is not configured.'
                : labels[failure.code]}
            </p>
          )}
          {!failure && leaseExpired && (
            <p className="text-xs font-medium text-negative" role="alert">
              {leaseExpiredLabel}
            </p>
          )}
        </div>
      )}

      {view === 'diagnostics' ? (
        <ConnectedDiagnostics
          snapshot={snapshot}
          authentic={authentic}
          statusText={statusText}
          active={active}
          onRefresh={refresh}
        />
      ) : !snapshot ? (
        <main className="p-6 text-sm text-muted-foreground" role="status">
          {failure
            ? 'No evidence is displayed while disconnected or denied. Use Revalidate to retry.'
            : leaseExpired
              ? 'Protected evidence is withheld because the authorised lease expired. Use Revalidate to restore after valid revalidation.'
              : !active
                ? 'Connected session is inactive or offline. Protected evidence is withheld until the session is active and revalidated.'
                : 'Loading connected research session…'}
        </main>
      ) : view === 'overview' ? (
        <ConnectedOverview snapshot={snapshot} authentic={authentic} onView={setView} />
      ) : view === 'scenario-analysis' ? (
        <ConnectedScenarioAnalysis
          snapshot={snapshot}
          authentic={authentic}
          onInspectDecision={inspectFromSupporting}
        />
      ) : view === 'studies' ? (
        <ConnectedStudies snapshot={snapshot} authentic={authentic} onView={setView} />
      ) : (
        <main aria-label="Trading decisions" className="min-w-0">
          <section
            aria-label="Connected inventory"
            className="flex flex-wrap items-center gap-x-5 gap-y-1.5 border-b bg-card px-5 py-2.5 text-xs"
          >
            <span className="font-semibold">Study: {snapshot.study.study_id}</span>
            <span className="font-mono text-muted-foreground">Unique actionable decisions: {snapshot.inventory.unique_actionable}</span>
            <span className="font-mono text-muted-foreground">Lifecycle candidates (not chart qualified): {snapshot.inventory.lifecycle_candidates_not_chart_qualified}</span>
            <span className="font-mono text-muted-foreground">Exact split decisions: {snapshot.inventory.exact_split_decisions}</span>
          </section>
          <div className="decision-browser">
            <section className="decision-list flex min-w-0 flex-col border-r bg-sidebar" aria-label="Connected decisions">
              <div className="flex items-center justify-between border-b px-4 py-3">
                <h2 className="text-xs font-semibold">
                  Decision inventory
                  <span className="ml-1.5 rounded bg-secondary px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
                    {snapshot.page.total}
                  </span>
                </h2>
                <SlidersHorizontal className="size-3.5 text-muted-foreground" />
              </div>

              <p className="border-b bg-secondary/30 px-3 py-2 text-[11px] leading-relaxed text-muted-foreground">
                {authentic
                  ? `Saved IS research · ${snapshot.inventory.unique_actionable} unique actionable · SCENARIO_CONDITIONED`
                  : `Fictional PostgreSQL research · ${snapshot.inventory.unique_actionable} unique actionable`}
              </p>

              <form onSubmit={apply} className="space-y-2.5 border-b p-3">
                <label className="relative block">
                  <Search className="pointer-events-none absolute left-2.5 top-2.5 size-3.5 text-muted-foreground" />
                  <input
                    aria-label="UTC timestamp search"
                    placeholder="UTC timestamp prefix…"
                    className="h-8 w-full rounded border bg-background pl-8 pr-2 font-mono text-xs outline-none focus:border-primary"
                    value={search}
                    maxLength={25}
                    onChange={e => setSearch(e.target.value)}
                  />
                </label>

                <div className="grid grid-cols-2 gap-2">
                  <label className="grid gap-1 text-[10px] text-muted-foreground">
                    Category
                    <select aria-label="Category" className={control} value={category} onChange={e => setCategory(e.target.value)}>
                      <option value="all">All categories</option>
                      {categories.map(c => <option key={c} value={c}>{c}</option>)}
                    </select>
                  </label>
                  <label className="grid gap-1 text-[10px] text-muted-foreground">
                    Sort
                    <select aria-label="Sort" className={control} value={sort} onChange={e => setSort(e.target.value)}>
                      <option value="newest">Newest</option>
                      <option value="oldest">Oldest</option>
                    </select>
                  </label>
                </div>

                {category !== 'all' && (
                  <div className="grid grid-cols-2 gap-2">
                    <label className="grid gap-1 text-[10px] text-muted-foreground">
                      Modeled path
                      <select aria-label="Modeled path" className={control} value={path} onChange={e => setPath(e.target.value)}>
                        {paths.map(p => <option key={p} value={p}>{p}</option>)}
                      </select>
                    </label>
                    <label className="grid gap-1 text-[10px] text-muted-foreground">
                      Profile
                      <select aria-label="Profile" className={control} value={profile} onChange={e => setProfile(e.target.value)}>
                        {profiles.map(p => <option key={p} value={p}>{p}</option>)}
                      </select>
                    </label>
                  </div>
                )}

                <div className="grid grid-cols-2 gap-2">
                  <label className="grid gap-1 text-[10px] text-muted-foreground">
                    From UTC date
                    <input aria-label="From UTC date" type="date" className={control} value={from} onChange={e => setFrom(e.target.value)} />
                  </label>
                  <label className="grid gap-1 text-[10px] text-muted-foreground">
                    To UTC date
                    <input aria-label="To UTC date" type="date" className={control} value={to} onChange={e => setTo(e.target.value)} />
                  </label>
                </div>

                <div className="flex flex-wrap items-end justify-between gap-2">
                  <label className="grid gap-1 text-[10px] text-muted-foreground">
                    Page size
                    <select aria-label="Page size" className="h-8 rounded border bg-background px-2 text-xs" value={limit} onChange={e => setLimit(e.target.value)}>
                      {[1, 10, 50, 100].map(n => <option key={n} value={n}>{n}</option>)}
                    </select>
                  </label>
                  <div className="flex items-center gap-1.5">
                    {hasActiveFilter && (
                      <Button type="button" variant="ghost" size="sm" className="h-8 px-2 text-[10px] text-primary" onClick={clearFilters}>
                        <X className="size-3" />Clear
                      </Button>
                    )}
                    <Button type="submit" size="sm" className="h-8 text-xs">Apply filters</Button>
                  </div>
                </div>
              </form>

              <div className="border-b px-3 py-2 font-mono text-[10px] text-muted-foreground">
                Matching common decisions: {snapshot.page.total} · Page offset: {snapshot.page.offset}
              </div>

              <div className="sticky top-0 z-10 flex shrink-0 items-center justify-between border-b bg-sidebar px-3 py-2">
                <Button
                  variant="ghost"
                  size="icon"
                  className="size-7"
                  aria-label="Previous decision"
                  title="Previous decision"
                  disabled={position <= 0}
                  onClick={() => stepDecision(-1)}
                >
                  <ArrowLeft className="size-3.5" />
                </Button>
                <span className="font-mono text-[10px] text-muted-foreground">
                  {position >= 0 ? `${position + 1} / ${pageDecisions.length}` : `0 / ${pageDecisions.length}`}
                </span>
                <Button
                  variant="ghost"
                  size="icon"
                  className="size-7"
                  aria-label="Next decision"
                  title="Next decision"
                  disabled={position < 0 || position >= pageDecisions.length - 1}
                  onClick={() => stepDecision(1)}
                >
                  <ArrowRight className="size-3.5" />
                </Button>
              </div>

              <div className="decision-rows overflow-y-auto">
                {pageDecisions.length === 0 ? (
                  <p role="status" className="px-4 py-8 text-center text-xs text-muted-foreground">
                    No matching decisions.
                  </p>
                ) : (
                  pageDecisions.map(d => (
                    <ConnectedDecisionRow
                      key={d.decision_id}
                      decision={d}
                      selected={d.decision_id === selectedId}
                      onSelect={() => select(d.decision_id)}
                    />
                  ))
                )}
              </div>

              <div className="mt-auto flex items-center justify-between gap-2 border-t p-3">
                <Button variant="outline" size="sm" className="h-8 text-xs" disabled={snapshot.page.offset === 0} onClick={firstPage}>
                  First page
                </Button>
                <Button variant="outline" size="sm" className="h-8 text-xs" disabled={!snapshot.page.has_more} onClick={nextPage}>
                  Next page
                </Button>
              </div>
            </section>

            <ConnectedDecisionDetail snapshot={snapshot} />
          </div>
        </main>
      )}
    </ConnectedShell>
  );
}

function ConnectedDecisionRow({
  decision,
  selected,
  onSelect,
}: {
  decision: Decision;
  selected: boolean;
  onSelect: () => void;
}) {
  const disagrees = new Set(decision.scenarios.map(s => s.category)).size > 1;
  return (
    <Button
      variant="ghost"
      aria-label={'Select connected decision ' + decision.decision_id}
      aria-pressed={selected}
      onClick={onSelect}
      className={cn(
        'decision-row h-auto w-full flex-col items-stretch gap-0 whitespace-normal rounded-none border-b border-l-2 border-l-transparent px-3.5 py-3 text-left font-normal',
        selected && 'selected-decision border-l-primary bg-accent',
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="break-all font-mono text-[11px] font-medium">
          {decision.decision_id.slice(0, 10)} · {decision.decision_id.slice(11, 16)} UTC
        </span>
        {disagrees && (
          <span title="Scenarios disagree" className="shrink-0 text-pending">
            <GitCompareArrows className="size-3" />
          </span>
        )}
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        {decision.scenarios.map(s => {
          const tone = categoryTone(s.category);
          return (
            <span
              key={s.path + s.profile}
              title={`${laneLabel(s)}: ${s.category}`}
              aria-label={`${laneLabel(s)}: ${s.category}`}
              className={cn(
                'inline-flex h-[18px] min-w-8 items-center justify-center rounded-sm bg-secondary px-1.5 text-[9px] font-medium',
                toneText[tone],
              )}
            >
              <span className={cn('mr-1 size-1 rounded-full', toneBar[tone])} />
              {categoryPill(s.category)}
            </span>
          );
        })}
      </div>
    </Button>
  );
}

function ConnectedDecisionDetail({ snapshot }: { snapshot: ConnectedSnapshot }) {
  const detail = snapshot.detail;
  if (!detail) {
    return (
      <div className="flex min-h-[360px] flex-col items-center justify-center gap-2 p-8 text-center">
        <p className="text-sm font-medium">Select an exact decision to compare four scenario outcomes.</p>
        <p className="text-xs text-muted-foreground">
          {snapshot.inventory.unique_actionable} unique actionable IS decisions · SCENARIO_CONDITIONED · execution_valid=false
        </p>
      </div>
    );
  }

  return (
    <article aria-label={'Connected decision ' + detail.decision.decision_id} className="min-w-0 p-5">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b pb-4">
        <div>
          <h2 className="break-all font-mono text-base font-semibold">{detail.decision.decision_id}</h2>
          <p className="mt-1 text-xs text-muted-foreground">SCENARIO_CONDITIONED · execution_valid=false · IS only</p>
        </div>
        <span className="rounded border bg-secondary px-2 py-1 font-mono text-[10px] text-muted-foreground">
          Study: {snapshot.study.study_id}
        </span>
      </div>

      {snapshot.populationReview && (
        <p role="note" className="mt-3 rounded border border-pending/40 bg-pending-soft/30 px-3 py-2 text-xs">
          {snapshot.populationReview === 'AUTHENTIC'
            ? 'Authentic population integration — NOT VERIFIED'
            : 'Fictional population integration review only'} · scientific adoption PROPOSED. OOS SEALED; OOS economic consistency and full-window R NOT_VERIFIED. Modeled R withheld.
        </p>
      )}

      <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {detail.decision.scenarios.map(s => (
          <section aria-label={laneLabel(s)} key={s.path + s.profile} className="rounded border bg-card p-3">
            <h3 className="text-xs font-semibold">{laneLabel(s)}</h3>
            <p className={cn('mt-1 text-sm font-medium', toneText[categoryTone(s.category)])}>{s.category}</p>
            <p className="text-xs text-muted-foreground">{s.membership}</p>
          </section>
        ))}
      </div>

      {snapshot.chart && <ConnectedChart chart={snapshot.chart} study={snapshot.study} />}

      <details open={snapshot.chart?.status !== 'AVAILABLE'} className="mt-5 rounded border bg-card p-3 text-xs">
        <summary className="cursor-pointer font-medium">Categorical API (v1) disclosures</summary>
        <dl className="mt-2 grid gap-1 text-muted-foreground">
          <div className="flex gap-2"><dt className="font-medium text-foreground">Chart:</dt><dd>{detail.chart.status} / {detail.chart.reason_code}</dd></div>
          <div className="flex gap-2"><dt className="font-medium text-foreground">Detailed lifecycle:</dt><dd>{detail.detailed_lifecycle.status} / {detail.detailed_lifecycle.reason_code}</dd></div>
          <div className="flex gap-2"><dt className="font-medium text-foreground">Economics:</dt><dd>{detail.economics.status} / {detail.economics.reason_code}</dd></div>
        </dl>
      </details>

      <p className="mt-3 text-[11px] text-muted-foreground">
        Categories do not establish detailed reasons, observed fills, durations or returns.
      </p>
    </article>
  );
}
