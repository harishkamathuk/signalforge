import type { ReactNode } from "react";
import type { ExplorerCase, ExecutionProfile, PricePath } from "@/signalforge/types";
import { DecisionTimeline } from "./DecisionTimeline";
import { ExecutionProfileSelector } from "./ExecutionProfileSelector";
import { OutcomeExplanation } from "./OutcomeExplanation";
import { ScenarioOutcomeCard } from "./ScenarioOutcomeCard";
import { ScenarioPriceChart } from "./ScenarioPriceChart";
import { TechnicalDetails } from "./TechnicalDetails";

export function ExplorerView({ fcase, profile, path, onProfile, onPath, selector }: {
  fcase: ExplorerCase;
  profile: ExecutionProfile;
  path: PricePath;
  onProfile: (profile: ExecutionProfile) => void;
  onPath: (path: PricePath) => void;
  selector: ReactNode;
}) {
  const outcomes = fcase.outcomes[profile];
  const selected = outcomes[path];
  return (
    <main className="mx-auto max-w-[1400px] space-y-3 px-4 py-4 sm:px-6">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
        {selector}
        <ExecutionProfileSelector value={profile} onChange={onProfile} />
      </div>
      <section aria-label="Outcome comparison" className="grid gap-3 md:grid-cols-2">
        {(["OHLC", "OLHC"] as const).map((p) => (
          <ScenarioOutcomeCard key={p} outcome={outcomes[p]} selected={path === p} onSelect={() => onPath(p)} />
        ))}
      </section>
      <OutcomeExplanation text={fcase.explanation[profile]}
        sameOutcome={outcomes.OHLC.outcomeReason === outcomes.OLHC.outcomeReason}
        blockingState={selected.blockingState} />
      <ScenarioPriceChart fcase={fcase} outcome={selected} />
      <DecisionTimeline outcome={selected} candles={fcase.candles} authentic={!!fcase.evidence} />
      <TechnicalDetails fcase={fcase} outcome={selected} />
    </main>
  );
}
