import { createFileRoute } from "@tanstack/react-router";
import { z } from "zod";
import { CaseSelector } from "@/components/explorer/CaseSelector";
import { DecisionTimeline } from "@/components/explorer/DecisionTimeline";
import { ExecutionProfileSelector } from "@/components/explorer/ExecutionProfileSelector";
import { ExplorerHeader } from "@/components/explorer/ExplorerHeader";
import { OutcomeExplanation } from "@/components/explorer/OutcomeExplanation";
import { ScenarioOutcomeCard } from "@/components/explorer/ScenarioOutcomeCard";
import { ScenarioPriceChart } from "@/components/explorer/ScenarioPriceChart";
import { TechnicalDetails } from "@/components/explorer/TechnicalDetails";
import { getCase } from "@/signalforge/data";
import { parseSelection } from "@/signalforge/selection";

// Selection lives in the URL: the single source of truth for case, profile and path.
const searchSchema = z.object({
  case: z.string().optional(),
  profile: z.string().optional(),
  path: z.string().optional(),
});

export const Route = createFileRoute("/")({
  validateSearch: searchSchema,
  head: () => ({ meta: [{ title: "SignalForge — Backtest Explorer" }] }),
  component: Explorer,
});

function Explorer() {
  const search = Route.useSearch();
  const navigate = Route.useNavigate();
  const sel = parseSelection(search);
  const fcase = getCase(sel.caseId);
  const outcomes = fcase.outcomes[sel.profile];
  const selected = outcomes[sel.path];

  const set = (next: Partial<typeof sel>) => {
    const s = { ...sel, ...next };
    void navigate({ to: ".", search: { case: s.caseId, profile: s.profile, path: s.path }, replace: true, resetScroll: false });
  };

  return (
    <div className="min-h-screen bg-background text-foreground">
      <ExplorerHeader />
      <main className="mx-auto max-w-[1400px] space-y-3 px-4 py-4 sm:px-6">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
          {/* Changing case resets the selected path to High before low; the profile is kept. */}
          <CaseSelector value={sel.caseId} onChange={(caseId) => set({ caseId, path: "OHLC" })} />
          <ExecutionProfileSelector value={sel.profile} onChange={(profile) => set({ profile })} />
        </div>

        <section aria-label="Outcome comparison" className="grid gap-3 md:grid-cols-2">
          {(["OHLC", "OLHC"] as const).map((p) => (
            <ScenarioOutcomeCard key={p} outcome={outcomes[p]} selected={sel.path === p} onSelect={() => set({ path: p })} />
          ))}
        </section>

        <OutcomeExplanation
          text={fcase.explanation[sel.profile]}
          sameOutcome={fcase.id === "F1" && outcomes.OHLC.outcomeReason === outcomes.OLHC.outcomeReason}
          blocked={selected.outcomeReason === "BLOCKED"}
        />
        <ScenarioPriceChart fcase={fcase} outcome={selected} />
        <DecisionTimeline outcome={selected} candles={fcase.candles} />
        <TechnicalDetails fcase={fcase} outcome={selected} />
      </main>
    </div>
  );
}
