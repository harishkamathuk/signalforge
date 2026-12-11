import { cn } from "@/lib/utils";
import { formatPrice, outcomeValueLabel } from "@/signalforge/format";
import type { CompletedDecision, Maybe, ScenarioOutcome } from "@/signalforge/types";
import { toneText } from "./tone";

const fields = [
  ["Modeled entry", "entry"],
  ["Modeled stop", "stop"],
  ["Modeled target", "target"],
  ["Modeled exit", "exit"],
] as const;

function Detail({ label, value, className }: { label: string; value: string; className?: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className={cn("mt-0.5 break-words text-sm", className)}>{value}</dd>
    </div>
  );
}

export function PriceLevelSummary({ outcome, decision }: { outcome: ScenarioOutcome; decision: CompletedDecision }) {
  const blocked = outcome.lifecycle.includes("BLOCKED");
  const signalLabel = (level: Maybe<number>) => {
    if (blocked) return "Not applicable";
    return level.kind === "value" ? formatPrice(level) : level.availability ? level.reason : "Not specified";
  };

  return (
    <section aria-label="Selected scenario details" className="grid gap-x-6 gap-y-4 border-t px-4 py-3 lg:grid-cols-[1fr_1fr_2fr]">
      <div>
        <h3 className="text-xs font-semibold">Result</h3>
        <dl className="mt-2 grid grid-cols-2 gap-3">
          <Detail label="Outcome" value={outcome.headline} className={cn("font-semibold", toneText[outcome.tone])} />
          <Detail label="Gross modeled R" value={outcomeValueLabel(outcome, "rMultiple")} className="tabular-nums" />
        </dl>
      </div>
      <div>
        <h3 className="text-xs font-semibold">Setup levels</h3>
        <dl className="mt-2 grid grid-cols-2 gap-3">
          <Detail label="Raw trigger" value={signalLabel(decision.rawTrigger)} className="tabular-nums" />
          <Detail label="Signal stop" value={signalLabel(decision.signalStop)} className="tabular-nums" />
        </dl>
      </div>
      <div>
        <h3 className="text-xs font-semibold">Position levels</h3>
        <dl className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-2">
          {fields.map(([label, field]) => (
            <Detail key={field} label={label} value={outcomeValueLabel(outcome, field)} className="tabular-nums" />
          ))}
        </dl>
      </div>
    </section>
  );
}
