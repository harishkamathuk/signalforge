import { RadioGroup } from 'radix-ui'
import { useState } from 'react'
import {
  fictionalCases, pathLabels, paths, profileLabels,
  type CaseId, type CompletedDecision, type FictionalCase, type ModeledEvent,
  type Path, type PriceLevel, type Profile, type ScenarioOutcome,
} from './fictional'

const profiles = ['reference', 'adverse'] as const
const priceLevels = [
  ['entry', 'Modeled entry'], ['stop', 'Modeled stop'],
  ['target', 'Modeled target'], ['exit', 'Modeled exit'],
] as const satisfies readonly (readonly [PriceLevel, string])[]

const numbers = new Intl.NumberFormat('en-GB', { maximumFractionDigits: 2 })
const minuteFormat = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'UTC', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
})

function formatReturn(economics: ScenarioOutcome['economics']) {
  if (economics.kind === 'unspecified') return 'Not specified in prototype'
  if (economics.kind === 'no-fill') return 'Unavailable · no fill'
  const sign = economics.r > 0 ? '+' : economics.r < 0 ? '−' : ''
  return `${sign}${numbers.format(Math.abs(economics.r))}R`
}

function ExplorerHeader() {
  return (
    <header className="app-header">
      <div className="workspace flex items-center justify-between gap-4">
        <div className="brand flex items-center gap-3">
          <span className="brand-mark" aria-hidden="true">
            <svg width="19" height="19" viewBox="0 0 20 20" fill="none">
              <path d="M3 13.5h3.5l3-7 2.5 8 2-4h3" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </span>
          <span>SignalForge</span>
          <span className="brand-divider" aria-hidden="true">/</span>
          <span className="brand-area">Backtest Explorer</span>
        </div>
        <span className="fictional-label">Fictional research prototype</span>
      </div>
    </header>
  )
}

function CaseSelector({ caseId, onChange }: { caseId: CaseId; onChange: (id: CaseId) => void }) {
  return (
    <div className="case-control">
      <label className="field-label" htmlFor="case">Fictional case</label>
      <div className="select-wrap">
        <select id="case" value={caseId} onChange={(event) => {
          const item = Object.values(fictionalCases).find(({ id }) => id === event.target.value)
          if (item) onChange(item.id)
        }}>
          {Object.values(fictionalCases).map(({ id, title }) => <option key={id} value={id}>{id} — {title}</option>)}
        </select>
        <span className="chevron" aria-hidden="true" />
      </div>
    </div>
  )
}

function ExecutionProfileSelector({ profile, onChange }: { profile: Profile; onChange: (profile: Profile) => void }) {
  return (
    <div className="profile-control">
      <span className="field-label" id="profile-label">Execution assumptions</span>
      <RadioGroup.Root aria-labelledby="profile-label" className="segments" value={profile} orientation="horizontal"
        onValueChange={(value) => {
          const selected = profiles.find((option) => option === value)
          if (selected) onChange(selected)
        }}>
        {profiles.map((option) => (
          <RadioGroup.Item className="segment" key={option} value={option}>
            {profileLabels[option].title}
          </RadioGroup.Item>
        ))}
      </RadioGroup.Root>
    </div>
  )
}

function ScenarioOutcomeCard({ path, outcome, selected, onSelect }: {
  path: Path; outcome: ScenarioOutcome; selected: boolean; onSelect: () => void
}) {
  return (
    <label className="outcome-card" data-tone={outcome.tone}>
      <input className="sr-only" type="radio" name="price-path" value={path} checked={selected} onChange={onSelect}
        aria-labelledby={`path-${path} result-${path}`} aria-describedby={`return-${path} summary-${path}`} />
      <span className="card-path">
        <span id={`path-${path}`}>{pathLabels[path].title}</span>
        <span className="radio-dot" aria-hidden="true" />
      </span>
      <span className="card-result">
        <span id={`result-${path}`} className="outcome-title">{outcome.headline}</span>
        <span className="return" id={`return-${path}`} data-available={outcome.economics.kind === 'specified'}>{formatReturn(outcome.economics)}</span>
      </span>
      <span className="card-summary" id={`summary-${path}`}>{outcome.summary}</span>
    </label>
  )
}

function OutcomeExplanation({ explanation }: { explanation: string }) {
  return (
    <section className="explanation" aria-labelledby="explanation-title">
      <h2 id="explanation-title">Why the outcomes differ</h2>
      <p>{explanation} Intraminute order is assumed.</p>
    </section>
  )
}

function PriceLevelSummary({ economics }: { economics: ScenarioOutcome['economics'] }) {
  return (
    <section className="levels" aria-labelledby="levels-title">
      <h3 id="levels-title">Price levels</h3>
      <p className="muted detail-note">
        {economics.kind === 'specified' ? 'Fictional BTCUSD prices'
          : economics.kind === 'no-fill' ? 'Unavailable · no modeled fill'
            : 'Not specified in prototype'}
      </p>
      <dl className="price-grid">
        {priceLevels.map(([level, label]) => {
          const value = economics.kind === 'specified' ? economics.levels[level] : undefined
          return (
            <div key={level}>
              <dt>{label}</dt>
              {value === undefined ? <dd className="missing">Unavailable</dd> : <dd>{numbers.format(value)}</dd>}
            </div>
          )
        })}
      </dl>
    </section>
  )
}

function DecisionTimeline({ decision, outcome }: { decision: CompletedDecision; outcome: ScenarioOutcome }) {
  const events: readonly ModeledEvent[] = [
    {
      label: outcome.membership === 'BLOCKED' ? 'Actionable decision' : 'Signal confirmed',
      description: 'The five-minute decision completed.',
    },
    ...outcome.events,
  ]
  return (
    <section className="timeline-section" aria-labelledby="timeline-title">
      <h3 id="timeline-title">Decision timeline</h3>
      <p className="muted detail-note">
        Decision completed at <time dateTime={decision.intervalEnd}>{minuteFormat.format(new Date(decision.intervalEnd))} UTC</time>
      </p>
      <ol className="timeline" style={{ gridTemplateColumns: `repeat(${events.length}, minmax(0, 1fr))` }} data-tone={outcome.tone}>
        {events.map((event) => (
          <li key={event.label}>
            <span className="event-dot" aria-hidden="true" />
            <strong>{event.label}</strong>
            <p>{event.description}</p>
            {event.minuteBucket && <time dateTime={event.minuteBucket}>{minuteFormat.format(new Date(event.minuteBucket))} UTC bucket</time>}
          </li>
        ))}
      </ol>
    </section>
  )
}

function TechnicalDetails({ item, profile, path, outcome }: {
  item: FictionalCase; profile: Profile; path: Path; outcome: ScenarioOutcome
}) {
  return (
    <details className="technical">
      <summary>Technical details<span className="chevron" aria-hidden="true" /></summary>
      <div className="technical-content">
        <dl className="technical-grid">
          <div><dt>Price path</dt><dd><code>{pathLabels[path].id}</code></dd></div>
          <div><dt>Execution profile</dt><dd><code>{profileLabels[profile].id}</code></dd></div>
          <div><dt>Completed five-minute decision</dt><dd><time dateTime={item.decision.intervalEnd}>{item.decision.intervalEnd}</time></dd></div>
          <div><dt>Membership and state</dt><dd><code>{outcome.membership} / {outcome.state}</code></dd></div>
        </dl>
        <p>OHLC assumes the minute’s high comes before its low. OLHC assumes the reverse. Reference and Adverse vary modeled execution assumptions.</p>
        <dl className="definitions">
          <div><dt>R</dt><dd>Return in units of initial modeled entry-to-stop risk.</dd></div>
          <div><dt>ARMED</dt><dd>The setup is waiting for an entry.</dd></div>
          <div><dt>OPEN</dt><dd>A modeled position has entered and has yet to exit.</dd></div>
          <div><dt>EXPIRED</dt><dd>The setup ended without a modeled entry.</dd></div>
          <div><dt>BLOCKED</dt><dd>An earlier active setup prevented creation of the selected opportunity.</dd></div>
        </dl>
        <p>All decisions, states, and results are illustrative fictional data defined in this frontend.</p>
      </div>
    </details>
  )
}

export function Explorer() {
  const [selection, setSelection] = useState<{ caseId: CaseId; profile: Profile; path: Path }>({
    caseId: 'S02', profile: 'reference', path: 'high-first',
  })
  const { caseId, profile, path } = selection
  const item = fictionalCases[caseId]
  const comparison = item.profiles[profile]
  const outcome = comparison.outcomes[path]

  return (
    <>
      <ExplorerHeader />
      <main className="workspace">
        <div className="page-intro">
          <h1>Compare modeled outcomes</h1>
          <p>Review one fictional decision across two assumptions about price order within a minute.</p>
        </div>
        <div className="controls flex flex-wrap gap-x-5 gap-y-3">
          <CaseSelector caseId={caseId} onChange={(id) => setSelection((current) => ({ ...current, caseId: id, path: 'high-first' }))} />
          <ExecutionProfileSelector profile={profile} onChange={(value) => setSelection((current) => ({ ...current, profile: value }))} />
        </div>
        <section className="comparison" aria-labelledby="comparison-title">
          <h2 id="comparison-title">Outcome comparison</h2>
          <div role="radiogroup" className="grid gap-3 md:grid-cols-2" aria-labelledby="comparison-title">
            {paths.map((option) => (
              <ScenarioOutcomeCard key={option} path={option} outcome={comparison.outcomes[option]} selected={path === option}
                onSelect={() => setSelection((current) => ({ ...current, path: option }))} />
            ))}
          </div>
        </section>
        <OutcomeExplanation explanation={comparison.explanation} />
        <section className="selected-panel" aria-labelledby="selected-title">
          <div className="selected-heading flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
            <h2 id="selected-title">Selected scenario</h2>
            <p role="status">{pathLabels[path].title} <span aria-hidden="true">·</span> {profileLabels[profile].title}</p>
          </div>
          <div className="selected-grid">
            <PriceLevelSummary economics={outcome.economics} />
            <DecisionTimeline decision={item.decision} outcome={outcome} />
          </div>
        </section>
        <TechnicalDetails item={item} profile={profile} path={path} outcome={outcome} />
      </main>
    </>
  )
}
