import { ArrowRight, Database, FlaskConical, RefreshCw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { PageHeading, SectionTitle } from './shared';
import type { ConnectedView } from './ConnectedShell';
import type { ConnectedSnapshot } from '@/research/connected-client';
import { laneLabel, type Decision } from '@/research/connected-contract';

function decisionDisagrees(decision: Decision): boolean {
  return new Set(decision.scenarios.map(s => s.category)).size > 1;
}

const withheldMetrics = [
  ['Aggregate modeled R', 'Withheld — NOT_APPROVED (OOS sealed; modeled R withheld)'],
  ['Win rate', 'Withheld — NOT_APPROVED (aggregate economics not approved)'],
  ['Profit factor', 'Withheld — NOT_APPROVED (aggregate economics not approved)'],
  ['Drawdown', 'Withheld — NOT_APPROVED (aggregate economics not approved)'],
] as const;

export function ConnectedOverview({
  snapshot,
  authentic,
  onView,
}: {
  snapshot: ConnectedSnapshot;
  authentic: boolean;
  onView: (view: ConnectedView) => void;
}) {
  const { study, inventory } = snapshot;
  const subtitle = study.strategy_id
    ? `${study.strategy_id} · ${study.strategy_version ?? ''} · IS window ${study.is_start} to ${study.is_end}`
    : `IS window ${study.is_start} to ${study.is_end} · Instrument and strategy metadata UNAVAILABLE / NOT_PERSISTED`;

  return (
    <main aria-label="Study overview" className="mx-auto max-w-6xl p-5 lg:p-7">
      <PageHeading
        section="Research / Overview"
        title={`Study: ${study.study_id}`}
        subtitle={subtitle}
      />

      <section aria-label="Connected study provenance" className="mb-6 rounded border bg-card p-4">
        <div className="mb-3 text-xs font-medium text-primary">
          {authentic
            ? 'Connected authentic IS research · SCENARIO_CONDITIONED · execution_valid=false'
            : 'Connected fictional PostgreSQL research · not historical observations'}
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {[
            ['Unique actionable decisions', inventory.unique_actionable],
            ['Lifecycle candidates (not chart qualified)', inventory.lifecycle_candidates_not_chart_qualified],
            ['Exact split decisions', inventory.exact_split_decisions],
            ['Registered scenarios', inventory.scenarios.length],
          ].map(([label, value]) => (
            <div key={String(label)} className="rounded border bg-background p-4">
              <div className="text-xs text-muted-foreground">{label}</div>
              <div className="mt-2 font-mono text-2xl font-semibold tabular-nums">{value}</div>
            </div>
          ))}
        </div>
        <p className="mt-4 text-xs leading-relaxed text-muted-foreground">
          UTC IS window: {study.is_start} to {study.is_end}. Out-of-sample (OOS) data is SEALED.
          {snapshot.populationReview && (
            <> Population integration assurance: {snapshot.populationReview === 'AUTHENTIC'
              ? 'AUTHENTIC_POPULATION_NOT_VERIFIED'
              : 'FICTIONAL_INTEGRATED_REVIEW_ONLY'} · scientific adoption PROPOSED.</>
          )}
        </p>
      </section>

      <section aria-label="Research metric availability" className="mb-6 rounded border bg-card p-4">
        <SectionTitle>Research metric availability</SectionTitle>
        <dl className="divide-y text-xs">
          {withheldMetrics.map(([label, disclosure]) => (
            <div key={label} className="flex flex-wrap items-center justify-between gap-2 py-3">
              <dt>{label}</dt>
              <dd className="text-[11px] text-muted-foreground">{disclosure}</dd>
            </div>
          ))}
        </dl>
      </section>

      <div className="flex flex-wrap gap-3">
        <Button size="sm" className="gap-2 text-xs" onClick={() => onView('decisions')}>
          Browse trading decisions <ArrowRight className="size-3.5" />
        </Button>
        <Button variant="outline" size="sm" className="gap-2 text-xs" onClick={() => onView('scenario-analysis')}>
          Scenario analysis <ArrowRight className="size-3.5" />
        </Button>
        <Button variant="outline" size="sm" className="gap-2 text-xs" onClick={() => onView('studies')}>
          Bound study details <ArrowRight className="size-3.5" />
        </Button>
      </div>
    </main>
  );
}

export function ConnectedScenarioAnalysis({
  snapshot,
  authentic,
  onInspectDecision,
}: {
  snapshot: ConnectedSnapshot;
  authentic: boolean;
  onInspectDecision: (decisionId: string) => void;
}) {
  const { study, inventory, page } = snapshot;
  const pageDisagreements = page.decisions.filter(decisionDisagrees);

  return (
    <main aria-label="Scenario analysis" className="mx-auto max-w-6xl p-5 lg:p-7">
      <PageHeading
        section="Research / Scenario Analysis"
        title="Scenario Analysis"
        subtitle={`${study.study_id} · ${authentic ? 'CONNECTED AUTHENTIC' : 'CONNECTED FICTIONAL'} · IS only`}
      />

      <section aria-label="Scenario inventories" className="mb-6">
        <SectionTitle>Execution scenario inventories</SectionTitle>
        <p className="mb-3 text-xs text-muted-foreground">
          Each scenario has its own denominator. Scenario counts are alternative modeled outcomes of the same common decision timestamps, not four independent studies.
        </p>
        <div className="grid gap-3 sm:grid-cols-2">
          {inventory.scenarios.map(s => (
            <article key={s.path + s.profile} aria-label={laneLabel(s)} className="min-w-0 rounded border bg-card p-4">
              <h3 className="mb-3 text-sm font-semibold">{laneLabel(s)}</h3>
              <dl className="divide-y text-xs">
                {([
                  ['Actionable decisions', s.actionable],
                  ['Created setups', s.created],
                  ['Completed modeled', s.completed_modeled],
                  ['Target outcomes', s.target],
                  ['Stop outcomes', s.stop],
                  ['Expired lifecycle states', s.expired],
                  ['Blocked outcomes', s.blocked],
                  ['Censored', s.censored],
                  ['Unsupported', s.unsupported],
                ] as const).map(([label, value]) => (
                  <div key={label} className="flex flex-wrap justify-between gap-2 py-1.5">
                    <dt>{label}</dt>
                    <dd className="font-mono tabular-nums">{value}</dd>
                  </div>
                ))}
              </dl>
              <h4 className="mt-4 text-xs font-medium">Aggregate performance availability</h4>
              <dl className="mt-2 divide-y text-xs">
                {withheldMetrics.map(([label, disclosure]) => (
                  <div key={label} className="flex flex-wrap justify-between gap-2 py-1.5">
                    <dt>{label}</dt>
                    <dd className="text-[11px] text-muted-foreground">{disclosure}</dd>
                  </div>
                ))}
              </dl>
            </article>
          ))}
        </div>
      </section>

      <section aria-label="Current page outcome disagreement" className="rounded border bg-card p-4">
        <SectionTitle>Outcome disagreement (current page)</SectionTitle>
        <dl className="mb-3 grid gap-2 text-xs sm:grid-cols-2">
          <div>
            <dt className="text-muted-foreground">Disagreeing decisions on loaded page</dt>
            <dd className="mt-1 font-mono">{pageDisagreements.length} / {page.decisions.length}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Full-population disagreement enumeration</dt>
            <dd className="mt-1 text-[11px] text-muted-foreground">UNAVAILABLE / NOT_PERSISTED — not supplied by v1 API (no full-population scan performed)</dd>
          </div>
        </dl>
        {pageDisagreements.length > 0 ? (
          <div className="grid gap-2 sm:grid-cols-2">
            {pageDisagreements.map(decision => (
              <article key={decision.decision_id} className="min-w-0 rounded border bg-background p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="break-all font-mono text-xs font-medium">{decision.decision_id}</h3>
                  <Button
                    variant="link"
                    size="sm"
                    className="h-auto p-0 text-xs"
                    onClick={() => onInspectDecision(decision.decision_id)}
                  >
                    Inspect
                  </Button>
                </div>
                <dl className="mt-2 space-y-1 text-xs">
                  {decision.scenarios.map(s => (
                    <div key={s.path + s.profile} className="flex flex-wrap justify-between gap-2">
                      <dt className="text-muted-foreground">{laneLabel(s)}</dt>
                      <dd className="font-mono">{s.category}</dd>
                    </div>
                  ))}
                </dl>
              </article>
            ))}
          </div>
        ) : (
          <p role="status" className="text-xs text-muted-foreground">
            No outcome disagreement among the {page.decisions.length} decisions on the current page.
          </p>
        )}
      </section>
    </main>
  );
}

export function ConnectedStudies({
  snapshot,
  authentic,
  onView,
}: {
  snapshot: ConnectedSnapshot;
  authentic: boolean;
  onView: (view: ConnectedView) => void;
}) {
  const { study } = snapshot;
  const Icon = authentic ? Database : FlaskConical;

  return (
    <main aria-label="Backtest studies" className="mx-auto max-w-6xl p-5 lg:p-7">
      <PageHeading
        section="Research / Studies"
        title="Backtest Studies"
        subtitle="Single explicitly bound study for this connected session. No fictional studies are substituted or mixed in."
      />
      <article aria-label={study.study_id} className="max-w-2xl rounded border bg-card p-5">
        <div className="flex flex-wrap items-start gap-3">
          <Icon className="mt-1 size-5 shrink-0 text-primary" />
          <div className="min-w-0 flex-1">
            <h2 className="break-all text-sm font-semibold">{study.study_id}</h2>
            <p className="mt-1 text-xs text-muted-foreground">
              {study.strategy_id ? `${study.strategy_id} · ${study.strategy_version ?? ''}` : 'Strategy metadata UNAVAILABLE / NOT_PERSISTED'}
            </p>
          </div>
          <span className="text-xs font-medium text-positive">Connected</span>
        </div>
        <dl className="my-4 grid grid-cols-1 gap-3 border-y py-4 text-xs sm:grid-cols-2">
          <div>
            <dt className="text-muted-foreground">Data mode</dt>
            <dd className="mt-1 font-mono">{authentic ? 'AUTHENTIC (IS only)' : 'FICTIONAL (IS only)'}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Unique actionable decisions</dt>
            <dd className="mt-1 font-mono">{study.unique_actionable}</dd>
          </div>
          <div className="sm:col-span-2">
            <dt className="text-muted-foreground">UTC IS date range</dt>
            <dd className="mt-1 font-mono">{study.is_start} to {study.is_end}</dd>
          </div>
          <div className="sm:col-span-2">
            <dt className="text-muted-foreground">Instrument & extended metadata</dt>
            <dd className="mt-1 text-muted-foreground">
              {study.metadata_availability.status} / {study.metadata_availability.reason_code}
            </dd>
          </div>
        </dl>
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="outline" size="sm" className="gap-1.5 text-xs" onClick={() => onView('overview')}>
            View overview <ArrowRight className="size-3" />
          </Button>
          <Button size="sm" className="gap-1.5 text-xs" onClick={() => onView('decisions')}>
            Inspect decisions <ArrowRight className="size-3" />
          </Button>
        </div>
      </article>
    </main>
  );
}

export function ConnectedDiagnostics({
  snapshot,
  authentic,
  statusText,
  active,
  onRefresh,
}: {
  snapshot: ConnectedSnapshot | null;
  authentic: boolean;
  statusText: string;
  active: boolean;
  onRefresh: () => void;
}) {
  const rows: ReadonlyArray<[string, string]> = [
    ['Connection mode', authentic ? 'CONNECTED AUTHENTIC (owner-private)' : 'CONNECTED FICTIONAL'],
    ['Transport & evidence status', statusText],
    ['Bound study alias', snapshot ? snapshot.study.study_id : 'Not established'],
    ['Research window', snapshot
      ? `IS only (${snapshot.study.is_start} to ${snapshot.study.is_end})`
      : 'IS only — window not established'],
    ['Execution validity', 'execution_valid=false · SCENARIO_CONDITIONED'],
    ['Out-of-sample (OOS) data', 'SEALED · NOT_APPROVED'],
    ['Modeled R & aggregate economics', 'WITHHELD · NOT_APPROVED'],
    ['Indicator series, raw trigger & exact trace', 'UNAVAILABLE · NOT_PERSISTED'],
    ['Population assurance', snapshot?.populationReview
      ? (snapshot.populationReview === 'AUTHENTIC'
        ? 'sf367-authentic-population-v1 · AUTHENTIC_POPULATION_NOT_VERIFIED · adoption PROPOSED'
        : 'sf367-population-v1 · FICTIONAL_INTEGRATED_REVIEW_ONLY · adoption PROPOSED')
      : 'Representative or categorical contract'],
  ];

  return (
    <main aria-label="Data and diagnostics" className="mx-auto max-w-6xl p-5 lg:p-7">
      <PageHeading
        section="Research / Data & Diagnostics"
        title="Data & Diagnostics"
        subtitle="Connected session provenance, scientific restrictions and API field availability disclosures."
      >
        <Button variant="outline" size="sm" className="gap-1.5 text-xs" onClick={onRefresh} disabled={!active}>
          <RefreshCw className="size-3.5" />Revalidate
        </Button>
      </PageHeading>
      <section aria-label="Connected diagnostics" className="mb-6 rounded border bg-card p-4">
        <SectionTitle>Session provenance & disclosures</SectionTitle>
        <dl className="divide-y text-xs">
          {rows.map(([label, value]) => (
            <div key={label} className="py-3">
              <dt className="text-muted-foreground">{label}</dt>
              <dd className="mt-1 font-mono text-[11px]">{value}</dd>
            </div>
          ))}
        </dl>
      </section>
      <p className="text-xs text-pending">
        Read-only research inspection only. No live orders, no OOS access, no scientific adoption or trading readiness established.
      </p>
    </main>
  );
}
