import { describe, expect, it } from "vitest";
import { getCase } from "@/signalforge/data";
import { formatR } from "@/signalforge/format";

describe("fictional scenario outcomes", () => {
  it("S02 reference: high before low hits target +1.5R, low before high stops at -1R", () => {
    const o = getCase("S02").outcomes.REFERENCE;
    expect(o.OHLC.outcomeReason).toBe("TARGET");
    expect(formatR(o.OHLC.rMultiple)).toBe("+1.5R");
    expect(o.OLHC.outcomeReason).toBe("STOP");
    expect(formatR(o.OLHC.rMultiple)).toBe("\u22121R");
  });

  it("S02 adverse keeps classifications and shows no invented R or fills", () => {
    const o = getCase("S02").outcomes.ADVERSE;
    expect(o.OHLC.outcomeReason).toBe("TARGET");
    expect(o.OLHC.outcomeReason).toBe("STOP");
    for (const x of [o.OHLC, o.OLHC]) {
      expect(x.rMultiple.kind).toBe("unavailable");
      expect(x.entry.kind).toBe("unavailable");
      expect(x.events.some((e) => e.marker === "entryFill" && e.markerPrice !== undefined)).toBe(false);
    }
  });

  it("S01 low before high is invalidated: ARMED then EXPIRED, no fills or R", () => {
    const o = getCase("S01").outcomes.REFERENCE.OLHC;
    expect(o.headline).toBe("Invalidated before entry");
    expect(o.lifecycle).toEqual(["CREATED", "ARMED", "EXPIRED"]);
    expect(o.rMultiple.kind).toBe("unavailable");
    expect(o.events.some((e) => e.marker === "entryFill" || e.marker === "exitFill")).toBe(false);
  });

  it("F1 adverse blocks the second opportunity on both paths with no trade", () => {
    const o = getCase("F1").outcomes.ADVERSE;
    for (const x of [o.OHLC, o.OLHC]) {
      expect(x.headline).toBe("Blocked by earlier OPEN setup");
      expect(x.rMultiple.kind).toBe("unavailable");
      expect(x.events.some((e) => e.marker === "entryFill" || e.marker === "exitFill")).toBe(false);
    }
  });

  it("S02 candles stay on a coherent price scale and support the stated path ambiguity", () => {
    const c = getCase("S02").candles;
    expect(Math.min(...c.map((x) => x.low))).toBeGreaterThan(89000);
    expect(Math.max(...c.map((x) => x.high))).toBeLessThan(93000);
    // Before the wide minute, neither target nor stop is touched after entry.
    expect(c.slice(9, 18).every((x) => x.high < 92000 && x.low > 89500)).toBe(true);
    expect(c.slice(5, 9).every((x) => x.high < 90500)).toBe(true);
    expect(c[18]!.high).toBeGreaterThanOrEqual(92000);
    expect(c[18]!.low).toBeLessThanOrEqual(89500);
  });

  it("S01 candles: only the event minute touches trigger and stop", () => {
    const c = getCase("S01").candles;
    expect(c.slice(5, 10).every((x) => x.high < 90490.4 && x.low > 89500)).toBe(true);
    expect(c.slice(11).every((x) => x.high < 90490.4)).toBe(true);
  });
});
