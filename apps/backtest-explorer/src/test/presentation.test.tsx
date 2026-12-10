import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { DecisionTimeline } from "@/components/explorer/DecisionTimeline";
import { PriceLevelSummary } from "@/components/explorer/PriceLevelSummary";
import { CASES, getCase, SCENARIO_IDS } from "@/signalforge/data";
import { admitPresentation } from "@/signalforge/presentation";
import fixture from "@/signalforge/saved-projections.json";
import type { CaseId, ExecutionProfile, PricePath } from "@/signalforge/types";

afterEach(cleanup);
const cases: CaseId[] = ["S02", "S01", "F1"];
const profiles: ExecutionProfile[] = ["REFERENCE", "ADVERSE"];
const paths: PricePath[] = ["OHLC", "OLHC"];
const combinations = cases.flatMap((id) => profiles.flatMap((profile) => paths.map((path) => (
  { id, profile, path }
))));

describe("fictional saved projection", () => {
  it("constructs all Atlas cases through runtime admission", () => {
    for (const appCase of CASES) {
      const admitted = admitPresentation(appCase.id, fixture[appCase.id], appCase.candles);
      expect(appCase.decision).toEqual(admitted.decision);
      expect(appCase.outcomes).toEqual(admitted.outcomes);
    }
  });

  it.each(combinations)("$id $profile $path renders saved price and timeline semantics", ({ id, profile, path }) => {
    const appCase = getCase(id);
    const lane = fixture[id].lanes[SCENARIO_IDS[profile]][SCENARIO_IDS[path]];
    const outcome = appCase.outcomes[profile][path];
    const view = render(
      <>
        <PriceLevelSummary outcome={outcome} decision={appCase.decision} />
        <DecisionTimeline outcome={outcome} candles={appCase.candles} />
      </>,
    );
    const summary = within(screen.getByRole("region", { name: "Selected scenario details" }));
    const timeline = within(screen.getByRole("region", { name: "Decision timeline" }));
    expect(outcome.outcomeReason).toBe(lane.reason);
    expect(summary.getByText("Gross modeled R")).toBeVisible();
    if (lane.state !== "BLOCKED") {
      expect(timeline.getByText(/exact arming time is unavailable/i)).toBeVisible();
    }
    const fills = outcome.events.filter(({ marker }) => marker === "entryFill" || marker === "exitFill");
    if (lane.state === "CLOSED" && profile === "REFERENCE" && "entry_price" in lane) {
      expect(fills).toHaveLength(2);
      expect(fills.map(({ markerPrice }) => markerPrice)).toEqual([Number(lane.entry_price), Number(lane.exit_price)]);
      expect(outcome.rMultiple).toEqual({ kind: "value", value: Number(lane.r) });
      expect(timeline.getByText(/modeled entry → open/i)).toBeVisible();
    } else {
      expect(fills).toHaveLength(0);
      expect(outcome.rMultiple.kind).toBe("unavailable");
      expect(summary.getAllByText(lane.state === "EXPIRED" ? "No fill" : lane.state === "BLOCKED" ? "Not applicable" : "Not specified").length).toBeGreaterThan(0);
    }
    expect(outcome.events.some(({ marker }) => marker === "crossing")).toBe(false);
    if (lane.state === "BLOCKED") {
      expect(outcome.blockingState).toBe("OPEN");
      expect(timeline.getByText(/prevented creation/)).toBeVisible();
    }
    if (lane.state === "EXPIRED") {
      expect(timeline.queryByText(/modeled entry → open/i)).toBeNull();
    }
    view.unmount();
  });

  it("rejects unknown, partial, case-swapped and contradictory projections", () => {
    const { candles } = getCase("S02");
    const original = fixture.S02;
    const input = {
      ...original,
      lanes: { ...original.lanes, ADVERSE_RAW: { BTC_OHLC_PATH_V1: original.lanes.ADVERSE_RAW.BTC_OHLC_PATH_V1 } },
    };
    for (const invalid of [
      input,
      fixture.S01,
      { ...original, execution_valid: true },
      { ...original, schema: "unrecognised" },
      { ...original, source_content_hash: "not allowed" },
      { ...original, decision_end: "2026-07-01T00:00:00+00:00" },
      { ...original, decision_end: "2026-02-30T14:05:00+00:00" },
      { ...original, decision_end: "2026-01-15T14:06:00+00:00" },
      {
        ...original,
        lanes: {
          ...original.lanes,
          REFERENCE_RAW: {
            ...original.lanes.REFERENCE_RAW,
            BTC_OHLC_PATH_V1: { ...original.lanes.REFERENCE_RAW.BTC_OHLC_PATH_V1, entry_price: null },
          },
        },
      },
      {
        ...original,
        lanes: {
          ...original.lanes,
          ADVERSE_RAW: {
            ...original.lanes.ADVERSE_RAW,
            BTC_OHLC_PATH_V1: { ...original.lanes.ADVERSE_RAW.BTC_OHLC_PATH_V1, entry_price: "90500" },
          },
        },
      },
    ]) expect(() => admitPresentation("S02", invalid, candles)).toThrow("Fictional evidence presentation withheld.");
  });

  it("withholds a broken candle window without shifting modeled buckets", () => {
    const { candles } = getCase("S02");
    expect(() => admitPresentation("S02", fixture.S02, candles.filter((_, index) => index !== 10))).toThrow();
    expect(() => admitPresentation("S02", fixture.S02, candles.map((c, index) => (
      index === 2 ? { ...c, time: c.time + 1 } : c
    )))).toThrow();
    expect(() => admitPresentation("S02", fixture.S02, candles.map((c, index) => (
      index === 2 ? { ...c, low: c.high + 1 } : c
    )))).toThrow();
  });

  it("derives explanations from re-keyed admitted lanes, never stale case assertions", () => {
    const original = fixture.S02;
    const reference = original.lanes.REFERENCE_RAW;
    const swapped = {
      ...original,
      lanes: { ...original.lanes, REFERENCE_RAW: {
        BTC_OHLC_PATH_V1: reference.BTC_OLHC_PATH_V1,
        BTC_OLHC_PATH_V1: reference.BTC_OHLC_PATH_V1,
      } },
    };
    const admitted = admitPresentation("S02", swapped, getCase("S02").candles);
    expect(admitted.outcomes.REFERENCE.OHLC.outcomeReason).toBe("STOP");
    expect(admitted.explanation.REFERENCE).toContain("High before low: The saved lane closed at its stop.");
    expect(admitted.explanation.REFERENCE).toContain("Low before high: The saved lane closed at its target.");
    expect(admitted.explanation.REFERENCE).not.toContain("High before low: The saved lane closed at its target.");
    expect(() => admitPresentation("S02", { ...swapped, explanation: "High before low hits target" }, getCase("S02").candles)).toThrow();
  });

  it.each(["r", "target"])("rejects numerically inconsistent saved Reference %s", (defect) => {
    const original = fixture.S02;
    const row = original.lanes.REFERENCE_RAW.BTC_OHLC_PATH_V1;
    const forged = defect === "r" ? { ...row, r: "99" }
      : { ...row, modeled_target_price: "99999", exit_price: "99999" };
    const input = { ...original, lanes: { ...original.lanes,
      REFERENCE_RAW: { ...original.lanes.REFERENCE_RAW, BTC_OHLC_PATH_V1: forged },
    } };
    expect(() => admitPresentation("S02", input, getCase("S02").candles)).toThrow();
  });
});
