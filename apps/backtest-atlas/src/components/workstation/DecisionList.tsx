import { ArrowDownWideNarrow, ArrowLeft, ArrowRight, ChevronDown, Search, SlidersHorizontal, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { SCENARIOS } from '@/research/fixtures';
import { getScenario } from '@/research/provider';
import { scenarioOutcome, type ResearchDecision } from '@/research/types';
import { formatR } from '@/signalforge/format';
import { cn } from '@/lib/utils';
import { toneText, toneBar } from '@/components/explorer/tone';

export interface BrowserFilters { q: string; outcome: string; scenario: string; from: string; until: string; sort: string }
export function DecisionList({ decisions, total, selectedId, filters, onFilters, onSelect }: {
  decisions: ResearchDecision[]; total: number; selectedId: string; filters: BrowserFilters;
  onFilters: (next: Partial<BrowserFilters>) => void; onSelect: (id: string) => void;
}) {
  const position = decisions.findIndex((d) => d.id === selectedId);
  const selectedScenario = getScenario(filters.scenario);
  const active = Boolean(filters.q || filters.outcome !== 'all' || filters.from || filters.until || filters.scenario !== 'reference-ohlc' || filters.sort !== 'newest');
  const go = (offset: number) => { const decision = decisions[position + offset]; if (decision) onSelect(decision.id); };
  return <aside className="decision-list flex min-w-0 flex-col border-r bg-sidebar" aria-label="Decision browser">
    <div className="flex items-center justify-between border-b px-4 py-3"><h2 className="text-xs font-semibold">Decision inventory <span className="ml-1.5 rounded bg-secondary px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">{total}</span></h2><SlidersHorizontal className="size-3.5 text-muted-foreground" /></div>
    <p className="border-b bg-pending-soft/40 px-3 py-2 text-[11px] leading-relaxed" aria-label="Fixture provenance">24 fictional records · 3 original templates (S02, S01, F1) · 8 repetitions each. Synthetic dates; not independent observations or backtest evidence.</p>
    <div className="space-y-2.5 border-b p-3">
      <label className="relative block"><Search className="pointer-events-none absolute left-2.5 top-2.5 size-3.5 text-muted-foreground" /><input aria-label="Search decisions" placeholder="Search decision ID or date…" className="h-9 w-full rounded border bg-background pl-8 pr-3 text-xs outline-none focus:border-primary" value={filters.q} onChange={(e) => onFilters({ q: e.target.value })} /></label>
      <p className="text-[11px] text-muted-foreground">Inventory scenario: {selectedScenario.label}. Independent of chart inspection.</p>
      <div className="grid grid-cols-2 gap-2"><FilterSelect label="Filter outcome" value={filters.outcome} onChange={(outcome) => onFilters({ outcome })} options={[['all', 'All outcomes'], ['TARGET', 'Target reached'], ['STOP', 'Stop reached'], ['EXPIRED', 'Expired / invalidated'], ['BLOCKED', 'Blocked']]} /><FilterSelect label="Filter scenario" value={filters.scenario} onChange={(scenario) => onFilters({ scenario })} options={SCENARIOS.map((s) => [s.id, s.label])} /></div>
      <div className="grid grid-cols-2 gap-2"><label className="text-[10px] text-muted-foreground">From<input aria-label="Start date" type="date" className="mt-1 h-8 w-full min-w-0 rounded border bg-background px-2 font-mono text-[10px] text-foreground" value={filters.from} onChange={(e) => onFilters({ from: e.target.value })} /></label><label className="text-[10px] text-muted-foreground">To<input aria-label="End date" type="date" className="mt-1 h-8 w-full min-w-0 rounded border bg-background px-2 font-mono text-[10px] text-foreground" value={filters.until} onChange={(e) => onFilters({ until: e.target.value })} /></label></div>
      {active && <Button variant="ghost" size="sm" className="h-6 px-0 text-[10px] text-primary" onClick={() => onFilters({ q: '', outcome: 'all', scenario: 'reference-ohlc', from: '', until: '', sort: 'newest' })}><X className="size-3" />Clear filters</Button>}
    </div>
    <div className="flex items-center justify-between gap-2 border-b px-3 py-2"><span className="shrink-0 font-mono text-[10px] text-muted-foreground">{decisions.length} decisions</span><div className="flex items-center gap-1"><ArrowDownWideNarrow className="size-3 text-muted-foreground" /><FilterSelect label="Sort decisions" value={filters.sort} onChange={(sort) => onFilters({ sort })} options={[['newest', 'Newest first'], ['oldest', 'Oldest first'], ['r', 'Modeled R ↓'], ['duration', 'Duration ↓']]} borderless /></div></div>
    <div className="sticky top-0 z-10 flex shrink-0 items-center justify-between border-b bg-sidebar px-3 py-2"><Button variant="ghost" size="icon" className="size-7" aria-label="Previous decision" title="Previous decision" disabled={position <= 0} onClick={() => go(-1)}><ArrowLeft /></Button><span className="font-mono text-[10px] text-muted-foreground">{position >= 0 ? `${position + 1} / ${decisions.length}` : `0 / ${decisions.length}`}</span><Button variant="ghost" size="icon" className="size-7" aria-label="Next decision" title="Next decision" disabled={position < 0 || position >= decisions.length - 1} onClick={() => go(1)}><ArrowRight /></Button></div>
    <div className="decision-rows overflow-y-auto">
      {decisions.map((d) => {
        const o = scenarioOutcome(d, selectedScenario);
        return <Button key={d.id} variant="ghost" aria-label={`Select decision ${d.id}`} aria-pressed={d.id === selectedId} className={cn('decision-row h-auto w-full flex-col items-stretch gap-0 whitespace-normal rounded-none border-b border-l-2 border-l-transparent px-3.5 py-3 text-left font-normal', d.id === selectedId && 'selected-decision border-l-primary bg-accent')} onClick={() => onSelect(d.id)}>
          <div className="flex items-center justify-between gap-2"><span className="font-mono text-xs font-medium">{d.id} <span className="text-[9px] text-muted-foreground">· Template {d.templateId}</span></span><span className={cn('font-mono text-[11px]', toneText[o.tone])}>{o.rMultiple.kind === 'value' ? formatR(o.rMultiple) : o.outcomeReason === 'BLOCKED' ? 'Blocked' : o.lifecycle.includes('EXPIRED') ? 'Expired' : 'R unavailable'}</span></div>
          <div className="mt-1 flex items-center justify-between gap-2 font-mono text-[10px] text-muted-foreground"><span>{d.timestamp.slice(0, 10)} · {d.timestamp.slice(11, 16)}</span><span className="text-primary">LONG</span></div>
          <div className="mt-2 flex items-center gap-1.5">{SCENARIOS.map((s) => { const result = scenarioOutcome(d, s); return <span key={s.id} title={`${s.label}: ${result.headline}`} aria-label={`${s.label}: ${result.headline}`} className={cn('inline-flex h-[18px] min-w-8 items-center justify-center rounded-sm bg-secondary px-1.5 text-[9px] font-medium', toneText[result.tone])}><span className={cn('mr-1 size-1 rounded-full', toneBar[result.tone])} />{result.outcomeReason === 'TARGET' ? 'TGT' : result.outcomeReason === 'STOP' ? 'STP' : result.outcomeReason === 'BLOCKED' ? 'BLK' : 'EXP'}</span>; })}</div>
        </Button>;
      })}
      {decisions.length === 0 && <div className="px-5 py-12 text-center"><Search className="mx-auto mb-3 size-5 text-muted-foreground" /><p className="text-xs">No matching decisions</p><p className="mt-2 text-[11px] text-muted-foreground">Adjust the search or filters.</p></div>}
    </div>
  </aside>;
}
function FilterSelect({ label, value, options, onChange, borderless = false }: { label: string; value: string; options: Array<[string, string]>; onChange: (value: string) => void; borderless?: boolean }) {
  return <label className="relative min-w-0"><select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} className={cn('h-8 w-full min-w-0 appearance-none rounded bg-background pl-2 pr-5 text-[10px]', borderless ? 'bg-transparent' : 'border')}>{options.map(([id, text]) => <option key={id} value={id}>{text}</option>)}</select><ChevronDown className="pointer-events-none absolute right-1.5 top-2.5 size-2.5 text-muted-foreground" /></label>;
}
