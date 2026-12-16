import { cn } from "@/lib/utils";
import { PATH_LABEL, PROFILE_LABEL } from "@/signalforge/data";
import { bucketLabel } from "@/signalforge/format";
import type { ExplorerCandle, ModeledEvent, ScenarioOutcome } from "@/signalforge/types";

const dot: Record<ModeledEvent["state"], string> = {
  SIGNAL: "bg-signal",
  CREATED: "bg-signal",
  ARMED: "bg-pending",
  OPEN: "bg-foreground",
  CLOSED: "bg-foreground/60",
  EXPIRED: "bg-pending",
  BLOCKED: "bg-neutral-state",
};

export function DecisionTimeline({
  outcome,
  candles,
  authentic = false,
}: {
  outcome: ScenarioOutcome;
  candles: ExplorerCandle[];
  authentic?: boolean;
}) {
  const { events, lifecycle, assumptions } = outcome;
  return (
    <section aria-labelledby="timeline-heading" className="rounded-md border bg-card">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b px-4 py-2.5">
        <h2 id="timeline-heading" className="text-sm font-semibold">Decision timeline</h2>
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-xs text-muted-foreground">
          <span>{PATH_LABEL[assumptions.path]} · {PROFILE_LABEL[assumptions.profile]}</span>
          <span className="font-mono">{lifecycle.join(" → ")}</span>
        </div>
      </div>
      <ol className="grid gap-0 sm:grid-flow-col sm:auto-cols-fr">
        {events.map((e, i) => (
          <li key={`${e.title}-${i}`} className="relative min-w-0 border-b px-4 py-3 sm:border-b-0 sm:border-r sm:last:border-r-0">
            <div className="flex items-center gap-2">
              <span className={cn("size-2 shrink-0 rounded-full", dot[e.state])} aria-hidden />
              <span className="text-[13px] font-medium">{e.title}</span>
            </div>
            <div className="mt-0.5 font-mono text-[11px] text-muted-foreground">{bucketLabel(candles, e.bucketIndex)}</div>
            <p className="mt-1 text-xs leading-snug text-muted-foreground">{e.description}</p>
          </li>
        ))}
      </ol>
      <p className="border-t px-4 py-2 text-[11px] text-muted-foreground">
        {authentic ? "Timestamps mark admitted UTC minute buckets. Intraminute event order and exact event times are not observed." : "Timestamps mark illustrative one-minute buckets. Event order within a bucket is assumed."}
      </p>
    </section>
  );
}
