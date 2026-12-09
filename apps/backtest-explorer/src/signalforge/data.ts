import { buildCandles } from "./candles";
import f1SavedProjection from "./f1-saved-projection.json";
import type {
  ExecutionProfile,
  FictionalCase,
  Maybe,
  ModeledEvent,
  PricePath,
  ScenarioOutcome,
} from "./types";

// All values below are fictional and illustrative. They are not market history,
// research evidence or strategy results.

const v = (value: number): Maybe<number> => ({ kind: "value", value });
const NOT_SPECIFIED: Maybe<number> = { kind: "unavailable", reason: "Not specified in prototype" };
const NO_FILL: Maybe<number> = { kind: "unavailable", reason: "Unavailable — no fill" };
const NOT_CREATED: Maybe<number> = { kind: "unavailable", reason: "Unavailable — not created" };
const NONE: Maybe<number> = { kind: "unavailable", reason: "None" };

const pathName = (p: PricePath) => (p === "OHLC" ? "high before low" : "low before high");

// ---------------------------------------------------------------- S02
const S02_DECISION = 5;
const S02_ENTRY = 9;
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

function s02(profile: ExecutionProfile, path: PricePath): ScenarioOutcome {
  const target = path === "OHLC";
  const ref = profile === "REFERENCE";
  const exitPrice = target ? 92000 : 89500;
  const events: ModeledEvent[] = [
    {
      state: "SIGNAL",
      title: "Signal confirmed",
      description: "The completed five-minute interval closes and produces a long decision.",
      bucketIndex: S02_DECISION,
      marker: "signal",
    },
    {
      state: "ARMED",
      title: "ARMED",
      description: "Waiting for price to cross the raw trigger at 90,500. The signal-owned stop is 89,500.",
      bucketIndex: S02_DECISION,
    },
    {
      state: "OPEN",
      title: "Modeled entry → OPEN",
      description: ref
        ? "Price crosses the trigger in this minute; the modeled fill is 90,500."
        : "Price crosses the 90,500 base price. The adverse modeled fill price is not specified in this prototype.",
      bucketIndex: S02_ENTRY,
      marker: "entryFill",
      ...(ref ? { markerPrice: 90500 } : {}),
    },
    {
      state: "CLOSED",
      title: target ? "Target hit → CLOSED" : "Stop hit → CLOSED",
      description: `This minute's range touches both 92,000 and 89,500. Assuming ${pathName(path)}, the ${target ? "target" : "stop"} is reached first${ref ? `; modeled exit ${target ? "92,000" : "89,500"}.` : ". The adverse exit fill price is not specified."}`,
      bucketIndex: S02_EXIT,
      marker: "exitFill",
      ...(ref ? { markerPrice: exitPrice } : {}),
    },
  ];
  return {
    assumptions: { path, profile },
    headline: target ? "Target hit" : "Stopped out",
    tone: target ? "positive" : "negative",
    rMultiple: ref ? v(target ? 1.5 : -1) : NOT_SPECIFIED,
    outcomeReason: target ? "TARGET" : "STOP",
    summary: target
      ? "Entry fills at the trigger; the wide minute reaches the target first."
      : "Entry fills at the trigger; the wide minute reaches the stop first.",
    lifecycle: ["CREATED", "ARMED", "OPEN", "CLOSED"],
    actionable: true,
    modeledState: `CLOSED (${target ? "TARGET" : "STOP"})`,
    entry: ref ? v(90500) : NOT_SPECIFIED,
    stop: ref ? v(89500) : NOT_SPECIFIED,
    target: ref ? v(92000) : NOT_SPECIFIED,
    exit: ref ? v(exitPrice) : NOT_SPECIFIED,
    levels: ref
      ? [
          { kind: "trigger", label: "Trigger", price: 90500, basis: "raw", fromIndex: S02_DECISION, toIndex: S02_ENTRY },
          { kind: "signalStop", label: "Signal stop", price: 89500, basis: "raw", fromIndex: S02_DECISION, toIndex: S02_ENTRY },
          { kind: "entry", label: "Entry", price: 90500, basis: "modeled", fromIndex: S02_ENTRY, toIndex: S02_EXIT },
          { kind: "stop", label: "Stop", price: 89500, basis: "modeled", fromIndex: S02_ENTRY, toIndex: S02_EXIT },
          { kind: "target", label: "Target", price: 92000, basis: "modeled", fromIndex: S02_ENTRY, toIndex: S02_EXIT },
        ]
      : [
          { kind: "trigger", label: "Trigger (base)", price: 90500, basis: "raw", fromIndex: S02_DECISION, toIndex: S02_EXIT },
          { kind: "stop", label: "Stop (base)", price: 89500, basis: "raw", fromIndex: S02_DECISION, toIndex: S02_EXIT },
          { kind: "target", label: "Target (base)", price: 92000, basis: "raw", fromIndex: S02_ENTRY, toIndex: S02_EXIT },
        ],
    events: ref
      ? events
      : [
          ...events.slice(0, 2),
          { state: "OPEN", title: "Trigger crossing", description: "Hypothetical crossing of the 90,500 base price.", bucketIndex: S02_ENTRY, marker: "crossing", markerPrice: 90500 },
          events[2]!,
          { state: "CLOSED", title: target ? "Target crossing" : "Stop crossing", description: `Hypothetical crossing of the ${target ? "92,000" : "89,500"} base price.`, bucketIndex: S02_EXIT, marker: "crossing", markerPrice: exitPrice },
          events[3]!,
        ],
  };
}

// ---------------------------------------------------------------- S01
const S01_DECISION = 5;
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

function s01(profile: ExecutionProfile, path: PricePath): ScenarioOutcome {
  const ref = profile === "REFERENCE";
  const base: ModeledEvent[] = [
    { state: "SIGNAL", title: "Signal confirmed", description: "The completed five-minute interval closes and produces a long decision.", bucketIndex: S01_DECISION, marker: "signal" },
    { state: "ARMED", title: "ARMED", description: "Waiting for price to cross the raw trigger at 90,490.4. The signal-owned stop is 89,500.", bucketIndex: S01_DECISION },
  ];
  const armedLevels = (to: number) => [
    { kind: "trigger" as const, label: "Trigger", price: 90490.4, basis: "raw" as const, fromIndex: S01_DECISION, toIndex: to },
    { kind: "signalStop" as const, label: "Signal stop", price: 89500, basis: "raw" as const, fromIndex: S01_DECISION, toIndex: to },
  ];
  if (path === "OLHC") {
    return {
      assumptions: { path, profile },
      headline: "Invalidated before entry",
      tone: "pending",
      rMultiple: NO_FILL,
      outcomeReason: "INVALIDATED",
      summary: "The low reaches the signal stop before the trigger. The setup expires unfilled.",
      lifecycle: ["CREATED", "ARMED", "EXPIRED"],
      actionable: true,
      modeledState: "EXPIRED (unfilled)",
      entry: NONE,
      stop: NONE,
      target: NONE,
      exit: NONE,
      levels: armedLevels(S01_EVENT),
      events: [
        ...base,
        { state: "EXPIRED", title: "Invalidated → EXPIRED", description: "Assuming low before high, price reaches 89,500 before 90,490.4. The setup is invalidated and expires unfilled. No trade return exists.", bucketIndex: S01_EVENT, marker: "expiry" },
      ],
    };
  }
  return {
    assumptions: { path, profile },
    headline: "Entered, then stopped out",
    tone: "negative",
    rMultiple: ref ? v(-1) : NOT_SPECIFIED,
    outcomeReason: "STOP",
    summary: "The high crosses the trigger first, then the same minute falls to the stop.",
    lifecycle: ["CREATED", "ARMED", "OPEN", "CLOSED"],
    actionable: true,
    modeledState: "CLOSED (STOP)",
    entry: ref ? v(90490.4) : NOT_SPECIFIED,
    stop: ref ? v(89500) : NOT_SPECIFIED,
    target: NOT_SPECIFIED,
    exit: ref ? v(89500) : NOT_SPECIFIED,
    levels: armedLevels(S01_EVENT),
    events: [
      ...base,
      ...(ref
        ? []
        : [{ state: "OPEN" as const, title: "Trigger crossing", description: "Hypothetical crossing of the 90,490.4 base price.", bucketIndex: S01_EVENT, marker: "crossing" as const, markerPrice: 90490.4 }]),
      { state: "OPEN", title: "Modeled entry → OPEN", description: ref ? "Assuming high before low, price crosses the trigger first; modeled fill 90,490.4." : "Assuming high before low, the trigger is crossed first. The adverse fill price is not specified.", bucketIndex: S01_EVENT, marker: "entryFill", ...(ref ? { markerPrice: 90490.4 } : {}) },
      { state: "CLOSED", title: "Stop hit → CLOSED", description: ref ? "Later in the same minute the low reaches the stop; modeled exit 89,500." : "Later in the same minute the stop is reached. The adverse exit price is not specified.", bucketIndex: S01_EVENT, marker: "exitFill", ...(ref ? { markerPrice: 89500 } : {}) },
    ],
  };
}

// ---------------------------------------------------------------- F1
const F1_SIGNAL_START = 10;


const f1Candles = buildCandles(17, 45, [
  [0, 90320],
  [10, 90460],
  [15, 90520],
  [24, 90410],
  [33, 90560],
  [44, 90480],
]);

function f1Bucket(iso: string): number {
  const index = f1Candles.findIndex(({ time }) => time * 1000 === Date.parse(iso));
  if (index < 0) throw new Error("Fictional fixture bucket is outside the chart.");
  return index;
}

const F1_DECISION = f1Bucket(f1SavedProjection.decision_end);

function f1(profile: ExecutionProfile, path: PricePath): ScenarioOutcome {
  const registeredPath = path === "OHLC" ? "BTC_OHLC_PATH_V1" : "BTC_OLHC_PATH_V1";
  const registeredProfile = profile === "ADVERSE" ? "ADVERSE_RAW" : "REFERENCE_RAW";
  const lane = f1SavedProjection.lanes[registeredProfile][registeredPath];
  if ("blocking_state" in lane && lane.state === "BLOCKED" && lane.blocking_state === "OPEN") {
    return {
      assumptions: { path, profile },
      headline: "Blocked by earlier OPEN setup",
      tone: "neutral",
      rMultiple: NOT_CREATED,
      outcomeReason: lane.state,
      summary: "An earlier fictional position is still OPEN, so the second opportunity is never created.",
      lifecycle: ["BLOCKED"],
      actionable: true,
      modeledState: "BLOCKED — second opportunity not created",
      entry: NONE,
      stop: NONE,
      target: NONE,
      exit: NONE,
      levels: [],
      events: [
        { state: "OPEN", title: "Earlier opportunity still OPEN", description: "Under adverse execution, an earlier fictional position opened before this window remains OPEN.", bucketIndex: null },
        { state: "SIGNAL", title: "Actionable decision", description: "The completed five-minute interval produces a second actionable decision.", bucketIndex: F1_DECISION, marker: "signal" },
        { state: "BLOCKED", title: "BLOCKED", description: "The active earlier position prevents the second opportunity from being created. No second trade, fill or return exists.", bucketIndex: F1_DECISION, marker: "blocked" },
      ],
    };
  }
  if (!("terminal_bucket" in lane) || lane.state !== "EXPIRED" || lane.reason !== "VALIDITY_WINDOW_END") {
    throw new Error("Unsupported fictional F1 outcome.");
  }
  return {
    assumptions: { path, profile },
    headline: "Expired without entry",
    tone: "pending",
    rMultiple: NO_FILL,
    outcomeReason: lane.state,
    summary: "The saved fictional decision shows the second opportunity was created, armed and expired unfilled.",
    lifecycle: ["CREATED", "ARMED", "EXPIRED"],
    actionable: true,
    modeledState: "EXPIRED (unfilled)",
    entry: NONE,
    stop: NONE,
    target: NONE,
    exit: NONE,
    levels: [],
    events: [
      { state: "CLOSED", title: "Earlier opportunity closed", description: "Under reference execution, the earlier fictional position is no longer OPEN at decision time.", bucketIndex: null },
      { state: "SIGNAL", title: "Signal confirmed", description: "The completed five-minute interval produces a second decision; the opportunity is created.", bucketIndex: F1_DECISION, marker: "signal" },
      { state: "ARMED", title: "ARMED", description: "Waiting for the trigger. Trigger and stop levels are not specified in this prototype.", bucketIndex: F1_DECISION },
      { state: "EXPIRED", title: "EXPIRED at validity boundary", description: `The saved fictional outcome expired without entry under the ${pathName(path)} assumption.`, bucketIndex: f1Bucket(lane.terminal_bucket), marker: "expiry" },
    ],
  };
}

function build(fn: (p: ExecutionProfile, path: PricePath) => ScenarioOutcome) {
  return {
    REFERENCE: { OHLC: fn("REFERENCE", "OHLC"), OLHC: fn("REFERENCE", "OLHC") },
    ADVERSE: { OHLC: fn("ADVERSE", "OHLC"), OLHC: fn("ADVERSE", "OLHC") },
  };
}

export const CASES: FictionalCase[] = [
  {
    id: "S02",
    title: "Same setup, different exit",
    decision: { signalStartIndex: 0, decisionIndex: S02_DECISION, decisionTimeUtc: "2026-01-15 14:05 UTC", direction: "Long", rawTrigger: v(90500), signalStop: v(89500) },
    candles: s02Candles,
    explanation: {
      REFERENCE:
        "Both scenarios use the same fictional one-minute candles. When the high is assumed to occur first, the modeled position reaches its target. When the low occurs first, the modeled position reaches its stop. The actual intraminute ordering is not observed.",
      ADVERSE:
        "The outcome classifications are unchanged: high before low still reaches the target and low before high still reaches the stop. Adverse execution assumptions change the modeled fill prices and therefore the R result, but those adjustments are not specified in this prototype, so no adverse fills or R are shown.",
    },
    outcomes: build(s02),
  },
  {
    id: "S01",
    title: "Entry versus invalidation",
    decision: { signalStartIndex: 0, decisionIndex: S01_DECISION, decisionTimeUtc: "2026-01-15 14:05 UTC", direction: "Long", rawTrigger: v(90490.4), signalStop: v(89500) },
    candles: s01Candles,
    explanation: {
      REFERENCE:
        "One fictional minute touches both the trigger and the signal stop. Under the high-before-low assumption, the entry fills first and the position is then stopped out. Under the low-before-high assumption, the setup is invalidated before a modeled entry can occur. It expires unfilled. There is no trade return to calculate.",
      ADVERSE:
        "The classifications match Reference: high before low enters and is stopped out; low before high is invalidated and expires unfilled. Adverse fill prices and R for the filled path are not specified in this prototype.",
    },
    outcomes: build(s01),
  },
  {
    id: "F1",
    title: "Earlier setup blocks a second opportunity",
    decision: { signalStartIndex: F1_SIGNAL_START, decisionIndex: F1_DECISION, decisionTimeUtc: `${f1SavedProjection.decision_end.slice(0, 16).replace("T", " ")} UTC`, direction: "Long", rawTrigger: NOT_SPECIFIED, signalStop: NOT_SPECIFIED },
    candles: f1Candles,
    explanation: {
      REFERENCE:
        "Under reference execution, the earlier fictional position has already closed, so the second opportunity is created and ARMED. The saved fictional result records an expiry without entry on both price paths.",
      ADVERSE:
        "The adverse execution scenario leaves an earlier fictional position OPEN. That active position prevents the second opportunity from being created. The blocked opportunity must not be displayed as a losing trade or an expired filled position.",
    },
    outcomes: build(f1),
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
