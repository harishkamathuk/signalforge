import type { infer as Infer } from 'zod';
import { Suspense, useEffect } from 'react';
import { createFileRoute, useLocation } from '@tanstack/react-router';
import { schema as z } from '@/lib/csp-validation';
import { ConnectedEntry } from '@/components/workstation/ConnectedWorkspace';
import { WorkspaceShell } from '@/components/workstation/WorkspaceShell';
import { DecisionList, type BrowserFilters } from '@/components/workstation/DecisionList';
import { DecisionDetail } from '@/components/workstation/DecisionDetail';
import { UnavailableStudy, useWorkspace } from '@/components/workstation/shared';
import { filterDecisions, getScenario } from '@/research/provider';
import { workspaceQuery } from '@/research/queries';
import { resolveDecision, resolveScenario, resolveStudy } from '@/research/selection';
import { parseSelection } from '@/signalforge/selection';

// Ignore malformed or non-string URL selections instead of sending the route to its error boundary.
const optionalString = z.string().optional().catch(undefined);
const searchSchema = z.object({
  mode: z.unknown().optional(),
  study: optionalString,
  decision: optionalString,
  scenario: optionalString,
  q: optionalString,
  outcome: optionalString,
  filterScenario: optionalString,
  from: optionalString,
  until: optionalString,
  sort: optionalString,
  case: optionalString,
  profile: optionalString,
  path: optionalString,
});

export const Route = createFileRoute('/')({
  validateSearch: searchSchema,
  loaderDeps: ({ search }) => ({ studyId: resolveStudy(search.study), fixture: search.mode === undefined || search.mode === 'fixture' }),
  loader: ({ context, deps }) => deps.fixture ? context.queryClient.ensureQueryData(workspaceQuery(deps.studyId)) : undefined,
  head: () => ({ meta: [{ title: 'SignalForge — Backtest Atlas' }] }),
  component: Atlas,
});

function Atlas() {
  const search = Route.useSearch();
  const searchStr = useLocation({ select: location => location.searchStr });
  if (search.mode === 'connected-fictional' || search.mode === 'connected-authentic') {
    return <ConnectedEntry key={searchStr} authentic={search.mode === 'connected-authentic'} />;
  }
  if (search.mode !== undefined && search.mode !== 'fixture') return <main className="p-6"><p role="alert">Unsupported research mode. No data is displayed.</p><a href="/">Switch to fixture mode</a></main>;
  return <Suspense fallback={<p role="status" className="p-6">Loading fictional workspace…</p>}><DecisionBrowser /></Suspense>;
}

function DecisionBrowser() {
  const search = Route.useSearch();
  const navigate = Route.useNavigate();
  const { study, decisions } = useWorkspace();
  const scenario = resolveScenario(search);
  const filters = browserFilters(search);
  const visible = visibleDecisions(decisions, filters);
  const decision = resolveDecision(visible, search.decision ?? parseSelection(search).caseId);
  const canonicalId = decision?.id;
  useEffect(() => {
    if (search.decision === canonicalId && search.case === undefined) return;
    void navigate({ to: '/', search: (previous) => {
      const current = resolveDecision(visibleDecisions(decisions, browserFilters(previous)), previous.decision ?? parseSelection(previous).caseId);
      return { ...previous, decision: current?.id, case: undefined };
    }, replace: true, resetScroll: false });
  }, [canonicalId, search.decision, search.case, decisions, navigate]);
  const set = (next: Partial<Infer<typeof searchSchema>>) => {
    void navigate({ to: '/', search: (previous) => {
      const merged = { ...previous, ...next };
      const selected = resolveDecision(visibleDecisions(decisions, browserFilters(merged)), merged.decision ?? parseSelection(merged).caseId);
      return { ...merged, decision: selected?.id, case: undefined };
    }, replace: true, resetScroll: false });
  };

  return <WorkspaceShell>
    <main aria-label="Trading decisions" className="min-w-0">
      {study?.readiness !== 'ready' ? <UnavailableStudy /> :
        <div className="decision-browser">
          <DecisionList decisions={visible} total={decisions.length} selectedId={decision?.id ?? ''}
            filters={filters} onSelect={(id) => set({ decision: id })}
            onFilters={(next) => set({ ...(next.q !== undefined ? { q: next.q } : {}), ...(next.outcome !== undefined ? { outcome: next.outcome } : {}),
              ...(next.scenario !== undefined ? { filterScenario: next.scenario } : {}), ...(next.from !== undefined ? { from: next.from } : {}),
              ...(next.until !== undefined ? { until: next.until } : {}), ...(next.sort !== undefined ? { sort: next.sort } : {}) })} />
          {decision ? <DecisionDetail key={decision.id} decision={decision} selected={scenario}
            onScenario={(next) => set({ scenario: next.id })} /> :
            <div className="p-8 text-sm text-muted-foreground" role="status">No decision to inspect. Adjust or clear the filters.</div>}
        </div>}
    </main>
  </WorkspaceShell>;
}

function browserFilters(search: Infer<typeof searchSchema>): BrowserFilters {
  return {
    q: search.q ?? '',
    outcome: ['TARGET', 'STOP', 'EXPIRED', 'BLOCKED'].includes(search.outcome ?? '') ? search.outcome ?? 'all' : 'all',
    scenario: getScenario(search.filterScenario).id,
    from: search.from ?? '',
    until: search.until ?? '',
    sort: ['oldest', 'r', 'duration'].includes(search.sort ?? '') ? search.sort ?? 'newest' : 'newest',
  };
}
function visibleDecisions(decisions: import('@/research/types').ResearchDecision[], filters: BrowserFilters) {
  return filterDecisions(decisions, { query: filters.q, outcome: filters.outcome, scenario: getScenario(filters.scenario).id, from: filters.from, to: filters.until, sort: filters.sort });
}
