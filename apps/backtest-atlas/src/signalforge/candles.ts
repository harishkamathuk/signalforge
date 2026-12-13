import type { FictionalCandle } from "./types";

/** Fictional session start: 2026-01-15 14:00 UTC. Not market history. */
export const SESSION_START = Date.UTC(2026, 0, 15, 14, 0) / 1000;

function mulberry32(seed: number) {
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

type Override = Partial<Omit<FictionalCandle, "time">>;

/**
 * Deterministic fictional OHLCV: closes are interpolated between anchor points,
 * wicks get bounded seeded noise, and specific minutes can be overridden.
 */
export function buildCandles(
  seed: number,
  count: number,
  anchors: Array<[number, number]>,
  overrides: Record<number, Override> = {},
  maxWick = 45,
): FictionalCandle[] {
  const rand = mulberry32(seed);
  const closeAt = (i: number): number => {
    for (let k = 0; k < anchors.length - 1; k++) {
      const a = anchors[k];
      const b = anchors[k + 1];
      if (a && b && i >= a[0] && i <= b[0]) {
        const t = (i - a[0]) / (b[0] - a[0] || 1);
        return a[1] + (b[1] - a[1]) * t;
      }
    }
    return anchors.at(-1)?.[1] ?? 0;
  };
  const out: FictionalCandle[] = [];
  let prevClose = closeAt(0) - 20;
  for (let i = 0; i < count; i++) {
    const jitter = (rand() - 0.5) * 30;
    const open = prevClose;
    const close = Math.round(closeAt(i) + jitter);
    const high = Math.round(Math.max(open, close) + rand() * maxWick);
    const low = Math.round(Math.min(open, close) - rand() * maxWick);
    const volume = Math.round(8 + rand() * 10 + Math.abs(close - open) / 12);
    const o = overrides[i] ?? {};
    const candle: FictionalCandle = {
      time: SESSION_START + i * 60,
      open: o.open ?? open,
      high: o.high ?? high,
      low: o.low ?? low,
      close: o.close ?? close,
      volume: o.volume ?? volume,
    };
    out.push(candle);
    prevClose = candle.close;
  }
  return out;
}
