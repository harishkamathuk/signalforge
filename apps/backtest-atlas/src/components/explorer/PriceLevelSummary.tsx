import { cn } from "@/lib/utils";
import { formatPrice, formatR } from "@/signalforge/format";
import type { CompletedDecision, ScenarioOutcome } from "@/signalforge/types";
import { toneText } from "./tone";

export function PriceLevelSummary({ outcome, decision }: { outcome: ScenarioOutcome; decision: CompletedDecision }) {
  const items: Array<[string, string, boolean]> = [
    ["Raw trigger", formatPrice(decision.rawTrigger), decision.rawTrigger.kind === "value"],
    ["Signal stop", formatPrice(decision.signalStop), decision.signalStop.kind === "value"],
    ["Modeled entry", formatPrice(outcome.entry), outcome.entry.kind === "value"],
    ["Modeled stop", formatPrice(outcome.stop), outcome.stop.kind === "value"],
    ["Modeled target", formatPrice(outcome.target), outcome.target.kind === "value"],
    ["Modeled exit", formatPrice(outcome.exit), outcome.exit.kind === "value"],
  ];
  return (
    <div className="grid grid-cols-2 border-t sm:grid-cols-4 lg:grid-cols-8">
      <div className="border-b border-r px-3 py-2 lg:border-b-0">
        <div className="text-[11px] text-muted-foreground">Outcome</div>
        <div className={cn("text-sm font-semibold", toneText[outcome.tone])}>{outcome.outcomeReason}</div>
      </div>
      <div className="border-b border-r px-3 py-2 lg:border-b-0">
        <div className="text-[11px] text-muted-foreground">Modeled R</div>
        <div className={cn("font-mono", outcome.rMultiple.kind === "value" ? cn("text-sm", toneText[outcome.tone]) : "text-xs text-muted-foreground")}>
          {formatR(outcome.rMultiple)}
        </div>
      </div>
      {items.map(([k, val, has]) => (
        <div key={k} className="min-w-0 border-b border-r px-3 py-2 last:border-r-0 lg:border-b-0">
          <div className="text-[11px] text-muted-foreground">{k}</div>
          <div className={cn("truncate font-mono", has ? "text-sm" : "text-xs text-muted-foreground")} title={val}>{val}</div>
        </div>
      ))}
    </div>
  );
}
