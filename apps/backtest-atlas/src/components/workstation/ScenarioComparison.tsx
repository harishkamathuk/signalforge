import { Check, GitCompareArrows } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { SCENARIOS } from '@/research/fixtures';
import { duration, hasDisagreement } from '@/research/provider';
import { scenarioOutcome, type ResearchDecision, type ScenarioDefinition } from '@/research/types';
import { formatPrice, formatR } from '@/signalforge/format';
import type { Maybe } from '@/signalforge/types';
import { cn } from '@/lib/utils';
import { toneText } from '@/components/explorer/tone';

function shortValue(value: Maybe<number>, hasEntry: boolean, isR = false) {
  if (value.kind === 'value') return isR ? formatR(value) : formatPrice(value);
  return hasEntry ? 'Unavailable' : 'N/A';
}
export function ScenarioComparison({ decision, selected, onSelect }: { decision: ResearchDecision; selected: ScenarioDefinition; onSelect: (scenario: ScenarioDefinition) => void }) {
  return <section aria-label="Four-scenario comparison">
    <div className="mb-3 flex flex-wrap items-center justify-between gap-2"><h2 className="text-xs font-semibold">Execution scenario comparison</h2>{hasDisagreement(decision) && <span className="flex items-center gap-1.5 text-[10px] text-pending"><GitCompareArrows className="size-3.5" />Scenario disagreement</span>}</div>
    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">{SCENARIOS.map((scenario) => {
      const o = scenarioOutcome(decision, scenario);
      const active = selected.id === scenario.id;
      const holding = duration(decision, scenario);
      const hasEntry = o.lifecycle.includes('OPEN');
      return <Button key={scenario.id} variant="ghost" aria-label={`View ${scenario.label}`} aria-pressed={active} onClick={() => onSelect(scenario)} className={cn('scenario-option h-auto min-w-0 flex-col items-stretch gap-0 whitespace-normal rounded border bg-card p-3 text-left font-normal', active ? 'border-primary/60 bg-primary/5' : 'hover:border-muted-foreground/40')}>
        <div className="flex items-center justify-between gap-2"><span className="text-[11px] font-medium">{scenario.label}</span>{active ? <Check className="size-3.5 text-primary" /> : <span className="text-[9px] text-muted-foreground">{scenario.path === 'OHLC' ? 'O → H → L → C' : 'O → L → H → C'}</span>}</div>
        <div className="mt-2 flex items-start justify-between gap-3"><span className={cn('text-xs font-medium', toneText[o.tone])}>{o.headline}</span><span title={formatR(o.rMultiple)} className={cn('shrink-0 font-mono text-xs', o.rMultiple.kind === 'value' ? toneText[o.tone] : 'text-muted-foreground')}>{shortValue(o.rMultiple, hasEntry, true)}</span></div>
        <dl className="mt-3 grid grid-cols-4 gap-2 border-t pt-2 text-[9px]">{([['Entry', o.entry], ['Stop', o.stop], ['Target', o.target], ['Exit', o.exit]] as const).map(([name, value]) => <div key={name} className="min-w-0"><dt className="text-muted-foreground">{name}</dt><dd className="mt-0.5 break-words font-mono text-[10px]" title={formatPrice(value)}>{shortValue(value, hasEntry)}</dd></div>)}</dl>
        <div className="mt-2 border-t pt-1.5 text-[9px] text-muted-foreground" title={holding.kind === 'value' ? 'Elapsed one-minute buckets, not an exact intraminute timestamp' : holding.reason}>Duration: {holding.kind === 'value' ? `~${holding.value} min · modeled buckets` : holding.kind === 'not-applicable' ? 'Not applicable · no entry' : `${holding.kind === 'missing' ? 'Missing' : 'Unavailable'} · ${holding.reason}`}</div>
      </Button>;
    })}</div>
    <p className="mt-2 text-[10px] leading-relaxed text-muted-foreground">Alternative modeled outcomes of one decision, not four independent historical trades. N/A means no modeled fill; unavailable prices were not supplied.</p>
  </section>;
}
