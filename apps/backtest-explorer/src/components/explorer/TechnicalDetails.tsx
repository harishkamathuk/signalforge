import { PATH_LABEL, PROFILE_LABEL, SCENARIO_IDS } from "@/signalforge/data";
import type { ExplorerCase, ScenarioOutcome } from "@/signalforge/types";

const DEFS: Array<[string, string]> = [
  ["R", "Modeled return expressed as a multiple of the initial risk (entry minus signal-owned stop)."],
  ["ARMED", "A created setup waiting for price to cross its raw trigger. No position exists yet."],
  ["OPEN", "A modeled position has been entered and has not yet exited."],
  ["EXPIRED", "The setup ended without a modeled fill, through invalidation or reaching its validity boundary. No return exists."],
  ["BLOCKED", "An actionable decision did not create an opportunity because an earlier one was still ARMED or OPEN. No trade exists."],
];

export function TechnicalDetails({ fcase, outcome }: { fcase: ExplorerCase; outcome: ScenarioOutcome }) {
  const { path, profile } = outcome.assumptions;
  return (
    <details className="group rounded-md border bg-card">
      <summary className="cursor-pointer select-none px-4 py-2.5 text-sm font-semibold marker:text-muted-foreground">
        Technical details
      </summary>
      <div className="grid gap-5 border-t px-4 py-4 text-[13px] lg:grid-cols-2">
        <div className="min-w-0 space-y-4">
          <div>
            <h3 className="mb-1.5 text-xs font-medium uppercase tracking-wide text-muted-foreground">Registered scenario identifiers</h3>
            <table className="w-full text-left text-xs">
              <tbody>
                {(["OHLC", "OLHC"] as const).map((p) => (
                  <tr key={p} className="border-b last:border-b-0">
                    <td className="py-1 pr-3">{PATH_LABEL[p]}</td>
                    <td className="break-all py-1 font-mono">{SCENARIO_IDS[p]}</td>
                  </tr>
                ))}
                {(["REFERENCE", "ADVERSE"] as const).map((p) => (
                  <tr key={p} className="border-b last:border-b-0">
                    <td className="py-1 pr-3">{PROFILE_LABEL[p]}</td>
                    <td className="break-all py-1 font-mono">{SCENARIO_IDS[p]}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div>
            <h3 className="mb-1.5 text-xs font-medium uppercase tracking-wide text-muted-foreground">Selected scenario</h3>
            <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-xs">
              <dt className="text-muted-foreground">Case</dt><dd>{fcase.id} — {fcase.title}</dd>
              <dt className="text-muted-foreground">{fcase.evidence ? "Admitted decision time" : "Illustrative decision time"}</dt><dd className="font-mono">{fcase.decision.decisionTimeUtc}</dd>
              <dt className="text-muted-foreground">Direction</dt><dd>{fcase.decision.direction}</dd>
              <dt className="text-muted-foreground">Scenario</dt><dd className="break-all font-mono">{SCENARIO_IDS[path]} × {SCENARIO_IDS[profile]}</dd>
              <dt className="text-muted-foreground">Modeled state</dt><dd>{outcome.modeledState}</dd>
              <dt className="text-muted-foreground">Saved reason</dt><dd className="break-all font-mono">{outcome.outcomeReason}</dd>
              <dt className="text-muted-foreground">Actionable membership</dt><dd>{outcome.actionable ? "Member of the actionable decision set" : "Not actionable"}</dd>
            </dl>
          </div>
          <div className="space-y-1.5 text-xs leading-relaxed text-muted-foreground">
            <p><span className="font-medium text-foreground">Price-path assumption.</span> One-minute candles record open, high, low and close but not the order in which the high and low occurred. High before low (O→H→L→C) and low before high (O→L→H→C) are alternative assumptions applied to the same candles.</p>
            <p><span className="font-medium text-foreground">Execution assumption.</span> Reference fills at the raw crossing price. Adverse applies less favourable modeled fills, which change entry, exit and R, and can change position state. {fcase.evidence ? "Only explicitly approved saved values are shown; no observed fills or net profitability are implied." : "Adverse saved economics are validated internally and withheld from this presentation."}</p>
          </div>
        </div>
        <div className="min-w-0 space-y-4">
          <div>
            <h3 className="mb-1.5 text-xs font-medium uppercase tracking-wide text-muted-foreground">Definitions</h3>
            <dl className="space-y-1.5 text-xs">
              {DEFS.map(([k, d]) => (
                <div key={k} className="grid grid-cols-[72px_minmax(0,1fr)] gap-2">
                  <dt className="font-mono font-medium">{k}</dt>
                  <dd className="text-muted-foreground">{d}</dd>
                </div>
              ))}
            </dl>
          </div>
          <div className="rounded border border-pending/40 bg-pending-soft px-3 py-2 text-xs leading-relaxed">
            {fcase.evidence ? <><span className="font-medium">Owner-private admitted IS evidence.</span> This view shows one approved decision, four separately modeled lanes and admitted traded-source candles. Raw trigger, independent signal stop, exact event trace and indicator snapshots are unavailable. Strict UNKNOWN is not PASS; T09b remains unproven. Results are scenario-conditioned and execution_valid=false. Prices and gross modeled R do not establish observed fills or net profitability.</> : <><span className="font-medium">Fictional data and provenance.</span> Atlas displays a validated projection of fictional saved-format scenario outcomes. Candles did not generate the transcribed outcomes. Candle geometry, bucket placement and volume units are invented illustration. Saved event times identify modeled minute buckets. Raw trigger, independent signal stop, exact event trace, indicator snapshots and original volume provenance are unavailable. Results are scenario-conditioned and execution_valid=false.</>}
          </div>
        </div>
      </div>
    </details>
  );
}
