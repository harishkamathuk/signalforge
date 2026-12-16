import { Link } from '@tanstack/react-router';
import { SCENARIOS } from '@/research/fixtures';
import { hasDisagreement } from '@/research/provider';
import { scenarioOutcome, type Inventory, type ResearchDecision } from '@/research/types';
import { PageHeading, SectionTitle, UnavailableStudy, ValueText, useWorkspace } from './shared';

const counts = [
  ['decisions', 'Decision records'],
  ['created', 'Created setups'],
  ['completed', 'Completed modeled positions'],
  ['targets', 'Target outcomes'],
  ['stops', 'Stop outcomes'],
  ['expired', 'Expired lifecycle states'],
  ['blocked', 'Blocked outcomes'],
] as const;
const metrics = [
  ['modeledR', 'Aggregate modeled R'],
  ['winRate', 'Win rate'],
  ['profitFactor', 'Profit factor'],
  ['drawdown', 'Drawdown'],
] as const;

export function ScenarioInventory({ inventories }: { inventories: Inventory[] }) {
  return <section aria-label="Scenario inventories" className="mb-6">
    <SectionTitle>Execution scenario inventories</SectionTitle>
    <p className="mb-3 text-xs text-muted-foreground">Lifecycle counts overlap outcome counts. Expired lifecycle states include invalidation before entry as well as ordinary expiry.</p>
    <div className="grid gap-3 sm:grid-cols-2">
      {SCENARIOS.map((scenario) => {
        const inventory = inventories.find((item) => item.scenario === scenario.id);
        return <article key={scenario.id} aria-label={scenario.label} className="min-w-0 rounded border bg-card p-4">
          <h3 className="mb-3 text-sm font-semibold">{scenario.label}</h3>
          <dl className="divide-y text-xs">
            {counts.map(([key, label]) => <div key={key} className="flex flex-wrap justify-between gap-2 py-2"><dt>{label}</dt><dd><ValueText value={inventory ? { kind: 'value', value: inventory[key] } : { kind: 'unavailable', reason: 'Scenario inventory not supplied' }} /></dd></div>)}
          </dl>
          <h4 className="mt-4 text-xs font-medium">Aggregate performance availability</h4>
          <dl className="mt-2 divide-y text-xs">
            {metrics.map(([key, label]) => <div key={key} className="flex flex-wrap justify-between gap-2 py-2"><dt>{label}</dt><dd><ValueText value={inventory?.[key] ?? { kind: 'unavailable', reason: 'Scenario inventory not supplied' }} /></dd></div>)}
          </dl>
        </article>;
      })}
    </div>
  </section>;
}

export function DisagreementSummary({ decisions, studyId }: { decisions: ResearchDecision[]; studyId: string }) {
  const rows = decisions.filter(hasDisagreement);
  return <section aria-label="Outcome-reason disagreement" className="rounded border bg-card p-4">
    <SectionTitle>Outcome-reason disagreement</SectionTitle>
    <dl className="mb-3 grid gap-2 text-xs sm:grid-cols-2">
      <div><dt>Disagreeing fixture records</dt><dd className="font-mono">{rows.length}</dd></div>
      <div><dt>Distinct disagreeing templates</dt><dd className="font-mono">{new Set(rows.map((row) => row.templateId)).size}</dd></div>
    </dl>
    <p className="mb-4 text-xs text-muted-foreground">Different authored outcome reasons across scenarios. Agreement in outcome reason does not establish agreement in fill price, timing or modeled R. Repetitions are not independent observations.</p>
    {rows.length ? <div className="grid gap-2 sm:grid-cols-2">{rows.map((decision) => <article key={decision.id} aria-label={`Disagreement ${decision.id}`} className="min-w-0 rounded border p-3">
      <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="text-xs font-medium">{decision.id} · Template {decision.templateId}</h3><Link to="/" search={{ study: studyId, decision: decision.id, scenario: 'reference-ohlc' }} className="text-xs text-primary underline" aria-label={`Inspect decision ${decision.id}`}>Inspect</Link></div>
      <p className="mt-1 break-words font-mono text-[10px] text-muted-foreground">{decision.timestamp} · synthetic UTC</p>
      <dl className="mt-2 space-y-1 text-xs">{SCENARIOS.map((scenario) => <div key={scenario.id} className="flex flex-wrap justify-between gap-2"><dt>{scenario.label}</dt><dd className="font-mono">{scenarioOutcome(decision, scenario).outcomeReason}</dd></div>)}</dl>
    </article>)}</div> : <p role="status" className="text-xs text-muted-foreground">{decisions.length ? 'No outcome-reason disagreement in supplied records.' : 'No fixture records supplied for comparison.'}</p>}
  </section>;
}

export function ScenarioAnalysis() {
  const { study, studyId, decisions, inventories } = useWorkspace();
  const ready = study?.readiness === 'ready';
  return <main aria-label="Scenario analysis" className="mx-auto max-w-6xl p-5 lg:p-7">
    <PageHeading section="Research / Scenario Analysis" title="Scenario Analysis" subtitle={ready ? `${study.name} · ${study.strategy} · ${study.version} · ${study.instrument}` : 'Authentic research is unavailable'} />
    {ready ? <>
      <section aria-label="Scenario fixture provenance" className="mb-6 rounded border bg-card p-4">
        <p className="text-xs font-medium text-pending">Fictional fixtures · not historical research</p>
        <dl className="my-3 grid gap-3 text-xs sm:grid-cols-3">
          <div><dt>Fixture records</dt><dd className="font-mono">{decisions.length}</dd></div>
          <div><dt>Original templates</dt><dd className="font-mono">{new Set(decisions.map((row) => row.templateId)).size}</dd></div>
          <div><dt>Registered scenarios</dt><dd className="font-mono">{SCENARIOS.length}</dd></div>
        </dl>
        <p className="text-xs text-muted-foreground">Synthetic period: {study.from} to {study.to}. Repeated templates are development coverage, not independent observations or backtest evidence.</p>
      </section>
      <ScenarioInventory inventories={inventories} />
      <DisagreementSummary decisions={decisions} studyId={studyId} />
    </> : <UnavailableStudy />}
  </main>;
}

export function DataDiagnostics() {
  const { study, status } = useWorkspace();
  const fields = [
    ['Authentic research connection', status.connection],
    ['Production data interface', status.productionInterface],
    ['Out-of-sample data', status.outOfSample],
    ['Indicator series', status.indicators],
    ['Provider-wide fixture inspection coverage', status.inspectionCoverage],
  ] as const;
  return <main aria-label="Data and diagnostics" className="mx-auto max-w-6xl p-5 lg:p-7">
    <PageHeading section="Research / Data & Diagnostics" title="Data & Diagnostics" subtitle="Provider-reported provenance and availability, not operational health monitoring." />
    <section aria-label="Provider diagnostics" className="mb-6 rounded border bg-card p-4">
      <SectionTitle>Provider-wide diagnostics</SectionTitle>
      <dl className="divide-y text-xs">
        <div className="py-3"><dt>Provider mode</dt><dd className="mt-1 font-medium">{status.mode}</dd></div>
        {fields.map(([label, value]) => <div key={label} className="py-3"><dt>{label}</dt><dd className="mt-1"><ValueText value={value} suffix={label === 'Provider-wide fixture inspection coverage' ? ' records' : ''} /></dd></div>)}
      </dl>
      <p className="mt-3 text-xs text-muted-foreground">Inspection coverage refers to all supplied fictional development records, not the selected study's historical coverage.</p>
    </section>
    <section aria-label="Selected study readiness" className="mb-6 rounded border bg-card p-4">
      <SectionTitle>Selected study readiness</SectionTitle>
      <p className="mb-2 text-xs">{study?.name ?? 'Study unavailable'}</p>
      {study?.readiness === 'ready' ? <p className="text-xs text-muted-foreground">Ready · fictional fixtures only.</p> : <UnavailableStudy />}
    </section>
    <p className="text-xs text-pending">Engineering demonstration only. No scientific qualification or trading readiness established.</p>
  </main>;
}
