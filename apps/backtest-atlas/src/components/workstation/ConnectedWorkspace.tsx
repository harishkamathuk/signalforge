import { ConnectedChart } from './ConnectedChart';
import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { categories, laneLabel, paths, profiles } from '@/research/connected-contract';
import { type ConnectedRequest, type ConnectedSnapshot, type FailureCode } from '@/research/connected-client';
import { useConnectedWorkspace } from '@/research/use-connected-workspace';

const defaultQuery = 'sort=newest&limit=50';
const labels: Record<FailureCode, string> = {
  INVALID_QUERY: 'Invalid or unsupported query.',
  EVIDENCE_UNAVAILABLE: 'Evidence denied or unavailable. No data is displayed.',
  TRANSPORT_DENIED: 'Transport denied. No data is displayed.',
  DISCONNECTED: 'Disconnected or response deadline exceeded.',
  NOT_CONFIGURED: 'Connected fictional server is not configured.',
  INVALID_RESPONSE: 'Invalid or incompatible response. No data is displayed.',
  INVALID_SELECTION: 'Invalid or unknown explicit study or decision.',
  STALE_CONTINUATION: 'Continuation invalidated.',
};
const control = 'rounded border bg-background px-2 py-1.5 text-sm';
const action = 'rounded border bg-secondary px-3 py-2 text-sm disabled:opacity-40';

export function ConnectedEntry({ authentic }: { authentic: boolean }) {
  const [initial, setInitial] = useState<ConnectedRequest | null>(null);
  const [invalid, setInvalid] = useState(false);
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
  if (invalid) return <ConnectedFrame authentic={authentic}><p role="alert">Invalid connected selection.</p></ConnectedFrame>;
  return initial ? <ConnectedWorkspace initial={initial} /> : <ConnectedFrame authentic={authentic}><p role="status">Connecting…</p></ConnectedFrame>;
}

function ConnectedFrame({ children, authentic }: { children: ReactNode; authentic: boolean }) {
  return <main className="dark min-h-screen bg-background text-foreground p-4 lg:p-7">
    <header className="mb-5 flex flex-wrap items-center justify-between gap-3 border-b pb-4">
      <div><h1 className="text-2xl font-semibold">SignalForge — Backtest Atlas</h1>
        <p className="text-sm text-primary">{authentic ? 'CONNECTED AUTHENTIC' : 'CONNECTED FICTIONAL'} · IS only</p>
      </div>
      {!authentic && <a className={action} href="/">Switch to fixture mode</a>}
    </header>
    <p className="mb-4 text-xs text-muted-foreground">{authentic ? 'Saved IS research · SCENARIO_CONDITIONED · execution_valid=false' : 'Fictional PostgreSQL research, not historical observations or executable trading evidence.'}</p>
    {children}
  </main>;
}

function ConnectedWorkspace({ initial }: { initial: ConnectedRequest }) {
  const { request, snapshot, failure, active, notice, change, refresh, setNotice } = useConnectedWorkspace(initial);
  const [search, setSearch] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [category, setCategory] = useState('all');
  const [path, setPath] = useState('BTC_OHLC_PATH_V1');
  const [profile, setProfile] = useState('REFERENCE_RAW');
  const [sort, setSort] = useState('newest');
  const [limit, setLimit] = useState('50');
  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const q = new URLSearchParams({ sort, limit });
    if (search !== '') q.set('search', search);
    if (from !== '') q.set('from', from);
    if (to !== '') q.set('to', to);
    if (category !== 'all') {
      q.set('path', path); q.set('profile', profile); q.set('category', category);
    }
    setNotice('');
    change({ ...request, query: q.toString(), cursor: null, decision: null });
  }
  function select(id: string) {
    setNotice('');
    change({ ...request, decision: id });
  }
  function nextPage() {
    if (snapshot?.page.next_offset == null || snapshot.page.continuation === null) return;
    setNotice('');
    change({ ...request, decision: null, cursor: {
      offset: snapshot.page.next_offset, continuation: snapshot.page.continuation,
    } });
  }
  function firstPage() {
    setNotice('');
    change({ ...request, cursor: null, decision: null });
  }
  function resetSelection() {
    setNotice('');
    change({ ...request, study: null, decision: null, cursor: null });
  }
  return <ConnectedFrame authentic={initial.mode === 'AUTHENTIC'}>
    <div className="flex flex-wrap items-center gap-3 mb-4">
      <button className={action} onClick={refresh} disabled={!active}>Revalidate</button>
      <button className={action} onClick={resetSelection}>Clear requested selection</button>
      <span role="status">{snapshot ? 'Transport ready · Evidence ready' : failure
        ? (failure.transportReady ? 'Transport was ready · Evidence not available' : 'Transport not established')
        : active ? 'Revalidating…' : 'Disconnected or inactive'}</span>
    </div>
    {notice && <p className="mb-3 text-sm" role="status">{notice}</p>}
    {failure && <p className="mb-3 text-sm" role="alert">{initial.mode === 'AUTHENTIC' && failure.code === 'NOT_CONFIGURED'
      ? 'Research server is not configured.' : labels[failure.code]}</p>}
    <form onSubmit={apply} className="flex flex-wrap items-end gap-3 border rounded p-3 mb-4">
      <label className="grid gap-1 text-xs">UTC timestamp search<input aria-label="UTC timestamp search" className={control} value={search} maxLength={25} onChange={e => setSearch(e.target.value)} /></label>
      <label className="grid gap-1 text-xs">From UTC date<input aria-label="From UTC date" className={control} type="date" value={from} onChange={e => setFrom(e.target.value)} /></label>
      <label className="grid gap-1 text-xs">To UTC date<input aria-label="To UTC date" className={control} type="date" value={to} onChange={e => setTo(e.target.value)} /></label>
      <label className="grid gap-1 text-xs">Category<select aria-label="Category" className={control} value={category} onChange={e => setCategory(e.target.value)}>
        <option value="all">All categories</option>{categories.map(c => <option key={c}>{c}</option>)}
      </select></label>
      <label className="grid gap-1 text-xs">Modeled path<select aria-label="Modeled path" className={control} disabled={category === 'all'} value={path} onChange={e => setPath(e.target.value)}>
        {paths.map(p => <option key={p}>{p}</option>)}
      </select></label>
      <label className="grid gap-1 text-xs">Profile<select aria-label="Profile" className={control} disabled={category === 'all'} value={profile} onChange={e => setProfile(e.target.value)}>
        {profiles.map(p => <option key={p}>{p}</option>)}
      </select></label>
      <label className="grid gap-1 text-xs">Sort<select aria-label="Sort" className={control} value={sort} onChange={e => setSort(e.target.value)}>
        <option value="newest">Newest</option><option value="oldest">Oldest</option>
      </select></label>
      <label className="grid gap-1 text-xs">Page size<select aria-label="Page size" className={control} value={limit} onChange={e => setLimit(e.target.value)}>
        {[1, 10, 50, 100].map(n => <option key={n} value={n}>{n}</option>)}
      </select></label>
      <button type="submit" className={action}>Apply filters</button>
    </form>
    {snapshot && <>
      <InventoryView snapshot={snapshot} />
      <section aria-label="Connected decisions" className="mt-5 border rounded p-3">
        <h2 className="text-lg font-semibold">Trading decisions</h2>
        <p className="text-xs text-muted-foreground my-2">Matching common decisions: {snapshot.page.total} · Page offset: {snapshot.page.offset}</p>
        {snapshot.page.decisions.length === 0 ? <p role="status">No matching decisions.</p> :
          <div className="grid gap-2">{snapshot.page.decisions.map(d => <button className={action + ' text-left break-all'}
            key={d.decision_id} aria-label={'Select connected decision ' + d.decision_id}
            aria-pressed={snapshot.detail?.decision.decision_id === d.decision_id}
            onClick={() => select(d.decision_id)}>{d.decision_id}</button>)}</div>}
        <div className="flex flex-wrap gap-2 mt-3">
          <button className={action} disabled={snapshot.page.offset === 0} onClick={firstPage}>First page</button>
          <button className={action} disabled={!snapshot.page.has_more} onClick={nextPage}>Next page</button>
        </div>
      </section>
      <DecisionView snapshot={snapshot} />
    </>}
  </ConnectedFrame>;
}

function InventoryView({ snapshot }: { snapshot: ConnectedSnapshot }) {
  const inv = snapshot.inventory;
  return <section aria-label="Connected inventory" className="border rounded p-3">
    <h2 className="text-lg font-semibold">Study: {snapshot.study.study_id}</h2>
    <p className="text-xs text-muted-foreground">UTC window: {snapshot.study.is_start} to {snapshot.study.is_end} · Instrument and strategy metadata unavailable.</p>
    <p className="mt-2">Unique actionable decisions: {inv.unique_actionable}</p>
    <p>Lifecycle candidates (not chart qualified): {inv.lifecycle_candidates_not_chart_qualified}</p>
    <p>Exact split decisions: {inv.exact_split_decisions}</p>
    <div className="overflow-x-auto mt-3"><table className="text-xs w-full text-left">
      <thead><tr>{['Scenario', 'Actionable', 'Created', 'Completed modeled', 'Blocked', 'Target', 'Stop', 'Expired', 'Censored', 'Unsupported'].map(t => <th className="p-2" key={t}>{t}</th>)}</tr></thead>
      <tbody>{inv.scenarios.map(s => <tr key={s.path + s.profile} className="border-t">
        <th className="p-2">{laneLabel(s)}</th>{[s.actionable, s.created, s.completed_modeled, s.blocked, s.target, s.stop, s.expired, s.censored, s.unsupported].map((n, i) => <td key={i} className="p-2 tabular-nums">{n}</td>)}
      </tr>)}</tbody>
    </table></div>
    <p className="mt-2 text-xs text-muted-foreground">Each scenario has its own denominator. Scenario counts are not four independent studies.</p>
  </section>;
}

function DecisionView({ snapshot }: { snapshot: ConnectedSnapshot }) {
  const detail = snapshot.detail;
  if (!detail) return <p className="mt-4 text-sm">Select an exact decision to compare four scenario outcomes.</p>;
  return <article aria-label={'Connected decision ' + detail.decision.decision_id} className="mt-5 border rounded p-3">
    <h2 className="text-lg font-semibold break-all">{detail.decision.decision_id}</h2>
    <p className="text-xs text-muted-foreground">SCENARIO_CONDITIONED · execution_valid=false</p>
    {snapshot.populationReview && <p role="note" className="mt-2 text-xs">{snapshot.populationReview === "AUTHENTIC" ? "Authentic population integration — NOT VERIFIED" : "Fictional population integration review only"} · scientific adoption PROPOSED. OOS SEALED; OOS economic consistency and full-window R NOT_VERIFIED. Modeled R withheld.</p>}
    <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3 mt-3">
      {detail.decision.scenarios.map(s => <section aria-label={laneLabel(s)} key={s.path + s.profile} className="rounded border p-3">
        <h3 className="font-semibold">{laneLabel(s)}</h3>
        <p>{s.category}</p><p className="text-xs text-muted-foreground">{s.membership}</p>
      </section>)}
    </div>
    {snapshot.chart && <ConnectedChart chart={snapshot.chart} />}
    <details open={snapshot.chart?.status !== 'AVAILABLE'} className="mt-4 text-sm">
      <summary>Categorical API (v1) disclosures</summary>
      <dl className="grid gap-1 mt-2">
      <dt>Chart</dt><dd>{detail.chart.status} / {detail.chart.reason_code}</dd>
      <dt>Detailed lifecycle</dt><dd>{detail.detailed_lifecycle.status} / {detail.detailed_lifecycle.reason_code}</dd>
      <dt>Economics</dt><dd>{detail.economics.status} / {detail.economics.reason_code}</dd>
    </dl>
    </details>
    <p className="mt-2 text-xs text-muted-foreground">Categories do not establish detailed reasons, observed fills, durations or returns.</p>
  </article>;
}
