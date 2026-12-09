import { buildCandles } from "./candles";
import { admitPresentation } from "./presentation";
import savedProjections from "./saved-projections.json";
import type { ExecutionProfile, FictionalCase, PricePath } from "./types";

// These candles provide illustrative context only. Saved outcomes, prices and
// buckets come through the independently validated presentation envelope.

// ---------------------------------------------------------------- S02
const S02_EXIT = 18;

const s02Candles = buildCandles(
  2,
  45,
  [
    [0, 90050],
    [4, 90250],
    [8, 90420],
    [9, 90620],
    [17, 91300],
    [19, 90880],
    [30, 90720],
    [44, 90940],
  ],
  { [S02_EXIT]: { open: 91310, high: 92060, low: 89440, close: 90890, volume: 64 } },
);

// ---------------------------------------------------------------- S01
const S01_EVENT = 10;

const s01Candles = buildCandles(
  11,
  45,
  [
    [0, 90000],
    [4, 90150],
    [9, 90300],
    [11, 89720],
    [25, 89820],
    [44, 89900],
  ],
  { [S01_EVENT]: { open: 90300, high: 90560, low: 89420, close: 89700, volume: 58 } },
);

const f1Candles = buildCandles(17, 45, [
  [0, 90320],
  [10, 90460],
  [15, 90520],
  [24, 90410],
  [33, 90560],
  [44, 90480],
]);

export const CASES: FictionalCase[] = [
  {
    id: "S02",
    title: "Same setup, different exit",
    ...admitPresentation("S02", savedProjections.S02, s02Candles),
    candles: s02Candles,
    explanation: {
      REFERENCE:
        "Both scenarios use the same fictional one-minute candles. When the high is assumed to occur first, the modeled position reaches its target. When the low occurs first, the modeled position reaches its stop. The actual intraminute ordering is not observed.",
      ADVERSE:
        "The outcome classifications are unchanged: high before low still reaches the target and low before high still reaches the stop. The adverse lane outcomes are saved. Adverse prices and gross modeled R are withheld in this presentation.",
    },
  },
  {
    id: "S01",
    title: "Entry versus invalidation",
    ...admitPresentation("S01", savedProjections.S01, s01Candles),
    candles: s01Candles,
    explanation: {
      REFERENCE:
        "The saved high-before-low outcome records a modeled entry and stop in the same minute bucket. The low-before-high setup was invalidated before entry and expired unfilled. Raw trigger, independent signal stop and exact crossing times are unavailable.",
      ADVERSE:
        "The classifications match Reference: high before low enters and is stopped out; low before high is invalidated and expires unfilled. Adverse prices and gross modeled R are withheld in this presentation.",
    },
  },
  {
    id: "F1",
    title: "Earlier setup blocks a second opportunity",
    ...admitPresentation("F1", savedProjections.F1, f1Candles),
    candles: f1Candles,
    explanation: {
      REFERENCE:
        "Both saved reference lanes show the second opportunity was created and later expired without entry.",
      ADVERSE:
        "The adverse execution scenario leaves an earlier fictional position OPEN. That active position prevents the second opportunity from being created. The blocked opportunity must not be displayed as a losing trade or an expired filled position.",
    },
  },
];

export function getCase(id: string): FictionalCase {
  return CASES.find((c) => c.id === id) ?? CASES[0]!;
}

export const SCENARIO_IDS = {
  OHLC: "BTC_OHLC_PATH_V1",
  OLHC: "BTC_OLHC_PATH_V1",
  REFERENCE: "REFERENCE_RAW",
  ADVERSE: "ADVERSE_RAW",
} as const;

export const PATH_LABEL: Record<PricePath, string> = { OHLC: "High before low", OLHC: "Low before high" };
export const PROFILE_LABEL: Record<ExecutionProfile, string> = { REFERENCE: "Reference", ADVERSE: "Adverse" };
