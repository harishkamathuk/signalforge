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
