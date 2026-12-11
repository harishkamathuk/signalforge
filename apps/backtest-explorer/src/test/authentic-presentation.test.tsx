import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ExplorerView } from "@/components/explorer/ExplorerView";
import { admitAuthenticPresentation } from "@/signalforge/authentic-presentation";
import { outcomeValueLabel } from "@/signalforge/format";
import { wireFixture } from "./authentic-fixture";

describe("authentic one-decision presentation", () => {
  it("preserves exact saved gap values and all four lane states", () => {
    const view = admitAuthenticPresentation(wireFixture());
    expect(view.evidence?.tier).toBe("AUTHENTIC_IS");
    expect(view.candles.every(c => c.volume === null)).toBe(true);
    expect(view.outcomes.REFERENCE.OHLC.rMultiple).toEqual({ kind: "value", value: 2.25, exact: "2.2500" });
    expect(outcomeValueLabel(view.outcomes.REFERENCE.OHLC, "exit")).toBe("102.2500");
    expect(outcomeValueLabel(view.outcomes.ADVERSE.OHLC, "rMultiple")).toMatch(/withheld/i);
    expect(view.outcomes.ADVERSE.OLHC.blockingState).toBe("OPEN");
    expect(view.outcomes.REFERENCE.OLHC.lifecycle).toContain("EXPIRED");
    expect(view.outcomes.REFERENCE.OLHC.stop).toEqual({ kind: "value", value: 99, exact: "99" });
    expect(view.outcomes.REFERENCE.OLHC.entry).toMatchObject({ availability: "NOT_APPLICABLE" });
    const html = renderToStaticMarkup(<ExplorerView fcase={view} profile="REFERENCE" path="OHLC"
      onProfile={() => undefined} onPath={() => undefined} selector="Approved" />);
    expect(html).toContain("Admitted traded-source UTC candles");
    expect(html).toContain("102.2500");
    expect(html).toContain("histogram hidden");
    expect(html).not.toContain("Separate illustrative candles");
  });
  it("rejects metadata, missing lanes, non-IS context, invalid prices, null coercion and contradictory lifecycle", () => {
    const fixture = wireFixture();
    const ref = fixture.lanes.REFERENCE_RAW.BTC_OHLC_PATH_V1;
    for (const invalid of [
      { ...fixture, source_id: "forbidden" }, { ...fixture, execution_valid: true },
      { ...fixture, provenance: "FICTIONAL_CANONICAL_PROJECTION" },
      { ...fixture, candles: fixture.candles.slice(1) },
      { ...fixture, candles: fixture.candles.map((c, i) => i === 0 ? { ...c, volume: 0 } : c) },
      { ...fixture, candles: fixture.candles.map((c, i) => i === 0 ? { ...c, open: "0" } : c) },
      { ...fixture, lanes: { ...fixture.lanes, ADVERSE_RAW: {} } },
      { ...fixture, lanes: { ...fixture.lanes, REFERENCE_RAW: { ...fixture.lanes.REFERENCE_RAW,
        BTC_OHLC_PATH_V1: { ...ref, exit_bucket: "2026-07-01T00:00:00+00:00" } } } },
      { ...fixture, lanes: { ...fixture.lanes, REFERENCE_RAW: { ...fixture.lanes.REFERENCE_RAW,
        BTC_OHLC_PATH_V1: { ...ref, entry_price: { status: "SAVED", value: null } } } } },
    ]) expect(() => admitAuthenticPresentation(invalid)).toThrow();
  });
});

describe("frozen BTC lifecycle chronology", () => {
  const at = (offset: number) => new Date(Date.UTC(2026, 0, 1, 0, 5 + offset)).toISOString().replace(".000Z", "+00:00");
  function context() {
    const fixture = wireFixture();
    const last = fixture.candles.at(-1)!;
    for (let offset = 7; offset < 12; offset++) fixture.candles.push({ ...last, bucket_start: at(offset) });
    return fixture;
  }
  function expired(patch: Record<string, unknown>) {
    const fixture = context();
    return { ...fixture, lanes: { ...fixture.lanes, REFERENCE_RAW: { ...fixture.lanes.REFERENCE_RAW,
      BTC_OLHC_PATH_V1: { ...fixture.lanes.REFERENCE_RAW.BTC_OLHC_PATH_V1, ...patch } } } };
  }
  it.each([
    { valid_until_boundary: at(0), terminal_event_bucket: at(0) },
    { valid_until_boundary: at(10), terminal_event_bucket: at(10) },
    { terminal_event_bucket: at(4) },
    { terminal_event_bucket: at(6) },
    { strategy_cutoff_boundary: at(2) },
    { reason: "PRE_ENTRY_INVALIDATION", terminal_event_bucket: at(2), strategy_cutoff_boundary: at(2) },
    { reason: "STRATEGY_CUTOFF", terminal_event_bucket: at(2), strategy_cutoff_boundary: at(2) },
    { modeled_target_price: { status: "SAVED", value: "101.5" } },
    { modeled_target_price: { status: "UNAVAILABLE", reason_code: "NOT_PERSISTED" } },
  ])("rejects contradictory expired wire %j", patch => {
    expect(() => admitAuthenticPresentation(expired(patch))).toThrow();
  });
  it.each([
    {},
    { strategy_cutoff_boundary: at(5) },
    { strategy_cutoff_boundary: at(6) },
    { reason: "PRE_ENTRY_INVALIDATION", terminal_event_bucket: at(1), strategy_cutoff_boundary: at(2) },
    { modeled_target_price: { status: "WITHHELD", reason_code: "NOT_APPROVED" } },
  ])("preserves approved unfilled stop %j", patch => {
    const outcome = admitAuthenticPresentation(expired(patch)).outcomes.REFERENCE.OLHC;
    expect(outcome.stop).toEqual({ kind: "value", value: 99, exact: "99" });
    expect(outcome.target).toMatchObject({ availability: "modeled_target_price" in patch ? "WITHHELD" : "NOT_APPLICABLE" });
  });
  it("does not impose an armed-only cutoff or validity on an already filled position", () => {
    const fixture = context();
    const closed = fixture.lanes.REFERENCE_RAW.BTC_OHLC_PATH_V1;
    function candidate(patch: Record<string, unknown>) {
      return { ...fixture, lanes: { ...fixture.lanes, REFERENCE_RAW: { ...fixture.lanes.REFERENCE_RAW,
        BTC_OHLC_PATH_V1: { ...closed, strategy_cutoff_boundary: at(1), exit_bucket: at(7),
          terminal_event_bucket: at(7), ...patch } } } };
    }
    expect(admitAuthenticPresentation(candidate({})).outcomes.REFERENCE.OHLC.lifecycle).toContain("CLOSED");
    expect(() => admitAuthenticPresentation(candidate({ entry_bucket: at(1) }))).toThrow();
    expect(() => admitAuthenticPresentation(candidate({ valid_until_boundary: at(10) }))).toThrow();
  });
});
