import { ArrowUpRight, Clock3, GitCompareArrows } from 'lucide-react';
import { DecisionTimeline } from '@/components/explorer/DecisionTimeline';
import { ScenarioPriceChart } from '@/components/explorer/ScenarioPriceChart';
import { TechnicalDetails } from '@/components/explorer/TechnicalDetails';
import { toneText } from '@/components/explorer/tone';
import { duration } from '@/research/provider';
import { scenarioOutcome, type ResearchDecision, type ScenarioDefinition } from '@/research/types';
import { cn } from '@/lib/utils';
import { ScenarioComparison } from './ScenarioComparison';

export function DecisionDetail({ decision, selected, onScenario }: { decision: ResearchDecision; selected: ScenarioDefinition; onScenario: (scenario: ScenarioDefinition) => void }) {
  const outcome = scenarioOutcome(decision, selected);
  const holding = duration(decision, selected);
  return <article className="min-w-0" aria-label={`Decision ${decision.id} detail`}>
    <div className="flex flex-wrap items-center justify-between gap-3 border-b px-5 py-4"><div className="flex flex-wrap items-center gap-3"><h2 className="font-mono text-base font-semibold">{decision.id}</h2><span className="rounded border border-primary/20 bg-primary/10 px-1.5 py-0.5 text-[9px] font-medium text-primary">LONG <ArrowUpRight className="inline size-3" /></span><span className="text-xs text-muted-foreground">{decision.fixture.title}</span></div><span className="font-mono text-[10px] text-muted-foreground">{decision.timestamp.slice(0, 10)} · {decision.timestamp.slice(11, 16)} UTC</span></div>
    <p className="border-b px-5 py-2 text-[11px] text-muted-foreground">Fictional template {decision.templateId} · synthetic timestamp · not an independent observation</p>
    <div className="flex flex-wrap items-center justify-between gap-2 border-b bg-secondary/30 px-5 py-2"><div className="flex items-center gap-2 text-[10px]"><span className={cn('size-1.5 rounded-full', outcome.tone === 'positive' ? 'bg-positive' : outcome.tone === 'negative' ? 'bg-negative' : outcome.tone === 'pending' ? 'bg-pending' : 'bg-neutral-state')} /><span className={toneText[outcome.tone]}>{outcome.modeledState}</span><span className="text-muted-foreground">/ {selected.label}</span></div><span className="flex items-center gap-1.5 text-[10px] text-muted-foreground" title={holding.kind === 'value' ? 'Elapsed modeled minute buckets' : holding.reason}><Clock3 className="size-3" />{holding.kind === 'value' ? `~${holding.value} min` : holding.kind === 'not-applicable' ? 'No modeled entry' : holding.kind === 'missing' ? 'Duration missing' : 'Duration unavailable'}</span></div>
    <ScenarioPriceChart key={selected.id} fcase={decision.fixture} outcome={outcome} />
    <div className="space-y-5 px-5 py-4">
      <ScenarioComparison decision={decision} selected={selected} onSelect={onScenario} />
      <div className="flex items-start gap-2 border-l-2 border-pending/50 bg-pending-soft/40 px-3 py-2.5"><GitCompareArrows className="mt-0.5 size-3.5 shrink-0 text-pending" /><div><h3 className="text-[11px] font-medium">Why the outcomes differ</h3><p className="mt-1 text-[11px] leading-relaxed text-muted-foreground">{decision.fixture.explanation[selected.profile]}</p></div></div>
      <DecisionTimeline events={outcome.events} lifecycle={outcome.lifecycle} candles={decision.fixture.candles} />
      <TechnicalDetails fcase={decision.fixture} outcome={outcome} />
    </div>
  </article>;
}
