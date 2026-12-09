import { cn } from "@/lib/utils";
import { PATH_LABEL, PROFILE_LABEL } from "@/signalforge/data";
import { outcomeValueLabel } from "@/signalforge/format";
import type { ScenarioOutcome } from "@/signalforge/types";
import { toneBar, toneSoft, toneText } from "./tone";

export function ScenarioOutcomeCard({
  outcome,
  selected,
  onSelect,
}: {
  outcome: ScenarioOutcome;
  selected: boolean;
  onSelect: () => void;
}) {
  const { path, profile } = outcome.assumptions;
  const r = outcome.rMultiple;
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onSelect}
      className={cn(
        "group relative flex min-w-0 flex-col overflow-hidden rounded-md border bg-card p-4 pl-5 text-left transition-colors focus-visible:outline-2 focus-visible:outline-ring",
        selected ? "border-foreground/70 ring-1 ring-foreground/70" : "hover:border-foreground/30",
      )}
    >
      <span className={cn("absolute inset-y-0 left-0 w-1", toneBar[outcome.tone])} aria-hidden />
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
          {PATH_LABEL[path]} · {PROFILE_LABEL[profile]}
        </span>
        <span
          className={cn(
            "shrink-0 rounded px-1.5 py-0.5 text-[11px] font-medium",
            selected ? "bg-foreground text-background" : "text-muted-foreground",
          )}
        >
          {selected ? "Selected" : "Select"}
        </span>
      </div>
      <div className="mt-2 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <span className={cn("text-xl font-semibold tracking-tight", toneText[outcome.tone])}>{outcome.headline}</span>
        <span
          className={cn(
            "font-mono",
            r.kind === "value" ? cn("text-xl font-medium", toneText[outcome.tone]) : "text-xs text-muted-foreground",
          )}
        >
          {r.kind === "value" ? outcomeValueLabel(outcome, "rMultiple") : `R: ${outcomeValueLabel(outcome, "rMultiple")}`}
        </span>
      </div>
      <p className="mt-1.5 text-[13px] leading-snug text-muted-foreground">{outcome.summary}</p>
      <dl className={cn("mt-3 grid grid-cols-2 gap-x-3 gap-y-1 rounded px-2.5 py-2 text-xs sm:grid-cols-4", toneSoft[outcome.tone])}>
        {(
          [
            ["Entry", "entry"],
            ["Stop", "stop"],
            ["Target", "target"],
            ["Exit", "exit"],
          ] as const
        ).map(([k, field]) => (
          <div key={k} className="min-w-0">
            <dt className="text-muted-foreground">{k}</dt>
            <dd className={cn("font-mono break-words", outcome[field].kind === "unavailable" && "text-[11px] leading-tight text-muted-foreground")}>
              {outcomeValueLabel(outcome, field)}
            </dd>
          </div>
        ))}
      </dl>
    </button>
  );
}
