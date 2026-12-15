import { Link } from '@tanstack/react-router';
import { ArrowRight, Database, FlaskConical } from 'lucide-react';
import { PageHeading, SectionTitle, UnavailableStudy, ValueText, useWorkspace } from './shared';
import type { Study } from '@/research/types';

const metricLabels = [
  ['modeledR', 'Aggregate modeled R'],
  ['winRate', 'Win rate'],
  ['profitFactor', 'Profit factor'],
  ['drawdown', 'Drawdown'],
] as const;

export function StudyOverview() {
  const { study, studyId, decisions, inventories } = useWorkspace();
  const ready = study?.readiness === 'ready';
  const templateCount = new Set(decisions.map((decision) => decision.templateId)).size;
  const reference = inventories.find((inventory) => inventory.scenario === 'reference-ohlc');
  return <main aria-label="Study overview" className="mx-auto max-w-6xl p-5 lg:p-7">
    <PageHeading section="Research / Overview" title={study?.name ?? 'Study unavailable'} subtitle={ready ? `${study.instrument} · Strategy ${study.version}` : 'Authentic research is unavailable'} />
    {ready ? <>
      <section aria-label="Fixture provenance" className="mb-6 rounded border bg-card p-4">
        <div className="mb-3 text-xs font-medium text-pending">Fictional fixtures · not historical research</div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          {[['Fixture records', decisions.length], ['Original templates', templateCount], ['Scenarios', inventories.length]].map(([label, value]) =>
            <div key={label} className="rounded border bg-background p-4"><div className="text-xs text-muted-foreground">{label}</div><div className="mt-2 text-2xl font-semibold tabular-nums">{value}</div></div>)}
        </div>
        <p className="mt-4 text-xs leading-relaxed text-pending">Synthetic period: {study.from} to {study.to}. Repeated templates are development coverage, not independent observations or backtest evidence.</p>
      </section>
      <section aria-label="Research metric availability" className="mb-6 rounded border bg-card p-4">
        <SectionTitle>Research metric availability</SectionTitle>
        <dl className="divide-y">{metricLabels.map(([key, label]) => <div key={key} className="flex flex-wrap items-center justify-between gap-2 py-3 text-xs"><dt>{label}</dt><dd><ValueText value={reference?.[key] ?? { kind: 'unavailable', reason: 'Inventory not supplied' }} /></dd></div>)}</dl>
      </section>
      <Link to="/" search={{ study: studyId }} className="inline-flex items-center gap-2 rounded bg-primary px-4 py-2 text-xs font-medium text-primary-foreground">Browse decisions <ArrowRight className="size-4" /></Link>
    </> : <UnavailableStudy />}
    <Link to="/studies" search={{ study: studyId }} className="ml-0 mt-4 inline-flex items-center gap-2 rounded border px-4 py-2 text-xs sm:ml-3">Browse studies <ArrowRight className="size-4" /></Link>
  </main>;
}

function StudyCard({ study, active }: { study: Study; active: boolean }) {
  const ready = study.readiness === 'ready';
  const Icon = study.source === 'fictional' ? FlaskConical : Database;
  return <article aria-label={study.name} className="min-w-0 rounded border bg-card p-4">
    <div className="flex flex-wrap items-start gap-3"><Icon className="mt-1 size-5 shrink-0 text-muted-foreground" /><div className="min-w-0 flex-1"><h2 className="text-sm font-semibold">{study.name}</h2><p className="mt-1 text-xs text-muted-foreground">{ready ? `${study.instrument} · ${study.version}` : 'Authentic data source'}</p></div><span className={ready ? 'text-xs text-positive' : 'text-xs text-pending'}>{ready ? 'Ready' : 'Not connected'}</span></div>
    <dl className="my-4 grid grid-cols-1 gap-3 border-y py-4 text-xs sm:grid-cols-2">
      <div><dt className="text-muted-foreground">Source</dt><dd className="mt-1">{study.source === 'fictional' ? 'Fictional fixtures' : 'Authentic · unavailable'}</dd></div>
      <div><dt className="text-muted-foreground">Decision records</dt><dd className="mt-1 font-mono">{ready ? study.decisionCount : 'Unavailable'}</dd></div>
      <div className="sm:col-span-2"><dt className="text-muted-foreground">{study.source === 'fictional' ? 'Synthetic date range' : 'Date range'}</dt><dd className="mt-1">{ready ? `${study.from} to ${study.to}` : 'Unavailable'}</dd></div>
    </dl>
    <p className="mb-4 text-xs leading-relaxed text-muted-foreground">{ready ? 'Repeated fictional templates, not independent historical observations.' : 'No authentic data is connected. Fictional data will not be substituted.'}</p>
    <div className="flex flex-wrap items-center gap-3">
      <Link to="/overview" search={{ study: study.id }} className="inline-flex items-center gap-2 rounded border px-3 py-2 text-xs" aria-label={`View overview of ${study.name}`}>View overview <ArrowRight className="size-3" /></Link>
      {ready && <Link to="/" search={{ study: study.id }} className="inline-flex items-center gap-2 rounded bg-primary px-3 py-2 text-xs text-primary-foreground" aria-label={`Inspect decisions for ${study.name}`}>Inspect decisions <ArrowRight className="size-3" /></Link>}
      {active && <span className="text-xs text-muted-foreground">Active study</span>}
    </div>
  </article>;
}

export function StudyCatalogue() {
  const { studies, studyId } = useWorkspace();
  return <main aria-label="Backtest studies" className="mx-auto max-w-6xl p-5 lg:p-7">
    <PageHeading section="Research / Studies" title="Backtest Studies" subtitle="Registered studies and inspection availability. Only fictional fixtures are currently connected." />
    <div className="grid gap-4 xl:grid-cols-2">{studies.map((study) => <StudyCard key={study.id} study={study} active={study.id === studyId} />)}</div>
  </main>;
}
