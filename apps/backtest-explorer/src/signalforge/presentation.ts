import { z } from "zod";
import type {
  CaseId, ExecutionProfile, FictionalCandle, Maybe, ModeledEvent, PriceLevel, PricePath, ScenarioOutcome,
} from "./types";

const isStart = Date.parse("2025-10-31T00:00:00Z");
const isEnd = Date.parse("2026-07-01T00:00:00Z");
const minute = 60_000;
const bucket = z.string().regex(/^\d{4}-\d\d-\d\dT\d\d:\d\d:00\+00:00$/)
  .refine((value) => {
    const date = new Date(value);
    const time = date.getTime();
    return time >= isStart && time < isEnd
      && date.toISOString().replace(".000Z", "+00:00") === value;
  });

const decimal = z.string().max(84).regex(/^-?\d+(?:\.\d+)?$/)
  .refine((value) => Number.isFinite(Number(value)) && (Number(value) !== 0 || /^-?0+(?:\.0+)?$/.test(value)));
const price = decimal.refine((value) => Number(value) > 0);
const emptyEconomics = {
  entry_price: z.null(), modeled_stop_price: z.null(), modeled_target_price: z.null(),
  exit_price: z.null(), r: z.null(),
};
const closedBase = {
  membership: z.literal("CREATED"),
  state: z.literal("CLOSED"),
  reason: z.enum(["STOP", "TARGET"]),
  entry_bucket: bucket,
  exit_bucket: bucket,
  terminal_bucket: bucket,
};
const saved = z.strictObject({
  ...closedBase, economics: z.literal("SAVED"),
  entry_price: price, modeled_stop_price: price, modeled_target_price: price, exit_price: price, r: decimal,
});
const withheld = z.strictObject({
  ...closedBase, ...emptyEconomics, economics: z.literal("WITHHELD_ADVERSE"),
});
const expired = z.strictObject({
  ...emptyEconomics, membership: z.literal("CREATED"), state: z.literal("EXPIRED"),
  reason: z.enum(["PRE_ENTRY_INVALIDATION", "VALIDITY_WINDOW_END"]),
  economics: z.literal("NO_FILL"), terminal_bucket: bucket, entry_bucket: z.null(), exit_bucket: z.null(),
});
const blocked = z.strictObject({
  membership: z.literal("BLOCKED"), state: z.literal("BLOCKED"),
  reason: z.literal("ACTIVE_SETUP_BLOCKED"), blocking_state: z.enum(["OPEN", "ARMED"]),
});
const paths = {
  OHLC: "BTC_OHLC_PATH_V1",
  OLHC: "BTC_OLHC_PATH_V1",
} as const;
const reference = z.union([saved, expired, blocked]);
const adverse = z.union([withheld, expired, blocked]);
const presentation = z.strictObject({
  schema: z.literal("signalforge-explorer-fictional-v2"),
  provenance: z.literal("FICTIONAL_CANONICAL_PROJECTION"),
  case_id: z.enum(["S01", "S02", "F1"]),
  certainty: z.literal("SCENARIO_CONDITIONED"),
  execution_valid: z.literal(false),
  decision_end: bucket,
  lanes: z.strictObject({
    REFERENCE_RAW: z.strictObject({ [paths.OHLC]: reference, [paths.OLHC]: reference }),
    ADVERSE_RAW: z.strictObject({ [paths.OHLC]: adverse, [paths.OLHC]: adverse }),
  }),
});

type Lane = z.infer<typeof reference> | z.infer<typeof adverse>;
const unavailable: Maybe<number> = { kind: "unavailable", reason: "Not specified in saved presentation" };
const value = (amount: string | null): Maybe<number> => amount === null
  ? unavailable
  : { kind: "value", value: Number(amount) };

function reject(): never {
  throw new Error("Fictional evidence presentation withheld.");
}

// Exact fixed-point check on saved Reference decimals; never infer a missing level.
function hasApprovedTarget(entry: string, stop: string, target: string): boolean {
  const values = [entry, stop, target];
  const places = Math.max(...values.map((value) => value.split(".")[1]?.length ?? 0));
  const scaled = values.map((value) => {
    const [whole, fraction = ""] = value.split(".");
    return BigInt(`${whole}${fraction.padEnd(places, "0")}`);
  });
  return 2n * (scaled[2]!) === 5n * scaled[0]! - 3n * scaled[1]!;
}

function mapLane(
  lane: Lane, path: PricePath, profile: ExecutionProfile,
  decisionIndex: number, indexOf: (bucket: string) => number,
): ScenarioOutcome {
  const assumptions = { path, profile };
  const signal: ModeledEvent = {
    state: "SIGNAL", title: "Completed five-minute decision",
    description: "This fictional decision is shared by all four scenarios.",
    bucketIndex: decisionIndex, marker: "signal",
  };
  const armed: ModeledEvent = {
    state: "ARMED", title: "ARMED", description: "Created and awaiting entry. Exact arming time is unavailable.",
    bucketIndex: null,
  };
  const empty = { entry: unavailable, stop: unavailable, target: unavailable, exit: unavailable, rMultiple: unavailable };
  if (lane.state === "BLOCKED") {
    return {
      ...empty, assumptions, headline: `Blocked by earlier ${lane.blocking_state} setup`, tone: "neutral",
      outcomeReason: lane.reason, lifecycle: ["BLOCKED"], actionable: true,
      modeledState: "BLOCKED — second opportunity not created", levels: [],
      summary: `The verified fictional blocker remained ${lane.blocking_state}. No second opportunity was created.`,
      blockingState: lane.blocking_state,
      events: [signal, {
        state: "BLOCKED", title: "BLOCKED",
        description: `An earlier ${lane.blocking_state} opportunity prevented creation. No second trade or fill exists.`,
        bucketIndex: decisionIndex, marker: "blocked",
      }],
    };
  }

  const terminal = indexOf(lane.terminal_bucket);
  if (terminal < decisionIndex) reject();
  if (lane.state === "EXPIRED") {
    const invalidated = lane.reason === "PRE_ENTRY_INVALIDATION";
    const headline = invalidated ? "Invalidated before entry" : "Expired without entry";
    return {
      ...empty, assumptions, headline, tone: "pending", outcomeReason: lane.reason,
      lifecycle: ["CREATED", "ARMED", "EXPIRED"], actionable: true,
      modeledState: "EXPIRED (unfilled)", levels: [],
      summary: invalidated ? "The saved decision was invalidated before entry." : "The saved decision reached its validity boundary without entry.",
      events: [signal, armed, {
        state: "EXPIRED", title: headline, description: "No modeled entry, exit fill or gross modeled R exists.",
        bucketIndex: terminal, marker: "expiry",
      }],
    };
  }

  const entryIndex = indexOf(lane.entry_bucket);
  const exitIndex = indexOf(lane.exit_bucket);
  if (entryIndex < decisionIndex || entryIndex > exitIndex || exitIndex !== terminal) reject();
  const targetHit = lane.reason === "TARGET";
  const headline = targetHit ? "Target hit" : "Stopped out";
  const levels: PriceLevel[] = [];
  const entry = value(lane.entry_price);
  const stop = value(lane.modeled_stop_price);
  const target = value(lane.modeled_target_price);
  const exit = value(lane.exit_price);
  if (lane.economics === "SAVED") {
    const entryPrice = Number(lane.entry_price);
    const stopPrice = Number(lane.modeled_stop_price);
    const targetPrice = Number(lane.modeled_target_price);
    const exitPrice = Number(lane.exit_price);
    const r = Number(lane.r);
    if (!(stopPrice < entryPrice && entryPrice < targetPrice)
      || (targetHit ? exitPrice !== targetPrice || r <= 0 : exitPrice !== stopPrice || r >= 0)) reject();
    if (r !== (targetHit ? 1.5 : -1)
      || !hasApprovedTarget(lane.entry_price, lane.modeled_stop_price, lane.modeled_target_price)) reject();
    // A single bucket supports a fill marker, not a line extending into the next minute.
    if (entryIndex < exitIndex) {
      levels.push(
        { kind: "entry", label: "Modeled entry", price: entryPrice, basis: "modeled", fromIndex: entryIndex, toIndex: exitIndex },
        { kind: "stop", label: "Modeled stop", price: stopPrice, basis: "modeled", fromIndex: entryIndex, toIndex: exitIndex },
        { kind: "target", label: "Modeled target", price: targetPrice, basis: "modeled", fromIndex: entryIndex, toIndex: exitIndex },
      );
    }
  }

  const entryEvent: ModeledEvent = {
    state: "OPEN", title: "Modeled entry → OPEN",
    description: entry.kind === "value" ? "Saved modeled fill, bucket precision only." : "Saved entry bucket. Adverse fill price is withheld from this presentation.",
    bucketIndex: entryIndex,
    ...(entry.kind === "value" && { marker: "entryFill", markerPrice: entry.value }),
  };
  const exitEvent: ModeledEvent = {
    state: "CLOSED", title: `${headline} → CLOSED`,
    description: exit.kind === "value" ? "Saved modeled exit, bucket precision only." : "Saved exit bucket. Adverse fill price and R are withheld from this presentation.",
    bucketIndex: exitIndex,
    ...(exit.kind === "value" && { marker: "exitFill", markerPrice: exit.value }),
  };
  return {
    assumptions, headline, tone: targetHit ? "positive" : "negative",
    outcomeReason: lane.reason, lifecycle: ["CREATED", "ARMED", "OPEN", "CLOSED"], actionable: true,
    modeledState: `CLOSED (${lane.reason})`, summary: targetHit ? "The saved lane closed at its target." : "The saved lane closed at its stop.",
    entry, stop, target, exit, rMultiple: value(lane.r), levels,
    events: [signal, armed, entryEvent, exitEvent],
  };
}

export function admitPresentation(caseId: CaseId, input: unknown, candles: readonly FictionalCandle[]) {
  const parsed = presentation.safeParse(input);
  if (!parsed.success) reject();
  const projected = parsed.data;
  if (projected.case_id !== caseId) reject();
  const seen = new Map<number, number>();
  if (candles.length < 6 || candles.length > 120) reject();
  for (const [index, candle] of candles.entries()) {
    const time = candle.time * 1000;
    const previous = candles[index - 1];
    if (!Number.isSafeInteger(time) || time % minute !== 0 || time < isStart || time >= isEnd
      || (previous && previous.time * 1000 + minute !== time)
      || ![candle.open, candle.high, candle.low, candle.close, candle.volume].every(Number.isFinite)
      || candle.low <= 0 || candle.low > Math.min(candle.open, candle.close)
      || candle.high < Math.max(candle.open, candle.close) || candle.volume < 0) reject();
    seen.set(time, index);
  }
  const indexOf = (when: string) => seen.get(Date.parse(when)) ?? reject();
  const decisionIndex = indexOf(projected.decision_end);
  if (Date.parse(projected.decision_end) % (5 * minute) !== 0 || decisionIndex < 5) reject();
  const { REFERENCE_RAW, ADVERSE_RAW } = projected.lanes;
  const admitted = {
    decision: {
      signalStartIndex: decisionIndex - 5, decisionIndex,
      decisionTimeUtc: `${projected.decision_end.slice(0, 16).replace("T", " ")} UTC`,
      direction: "Long" as const, rawTrigger: unavailable, signalStop: unavailable,
    },
    outcomes: {
      REFERENCE: {
        OHLC: mapLane(REFERENCE_RAW[paths.OHLC], "OHLC", "REFERENCE", decisionIndex, indexOf),
        OLHC: mapLane(REFERENCE_RAW[paths.OLHC], "OLHC", "REFERENCE", decisionIndex, indexOf),
      },
      ADVERSE: {
        OHLC: mapLane(ADVERSE_RAW[paths.OHLC], "OHLC", "ADVERSE", decisionIndex, indexOf),
        OLHC: mapLane(ADVERSE_RAW[paths.OLHC], "OLHC", "ADVERSE", decisionIndex, indexOf),
      },
    },
  };
  const explain = (profile: ExecutionProfile) => {
    const pair = admitted.outcomes[profile];
    const describe = (path: PricePath) => {
      const lane = pair[path];
      const entry = lane.events.find((event) => event.state === "OPEN" && event.bucketIndex !== null)?.bucketIndex;
      const terminal = lane.events.find((event) => event.state === "CLOSED")?.bucketIndex;
      return `${path === "OHLC" ? "High before low" : "Low before high"}: ${lane.summary}${entry !== undefined && entry === terminal ? " Entry and exit share a modeled minute bucket; exact intraminute times are unavailable." : ""}`;
    };
    return `${describe("OHLC")} ${describe("OLHC")} These are transcribed fictional outcomes; the separately constructed chart candles did not produce them.`;
  };
  return { ...admitted, explanation: { REFERENCE: explain("REFERENCE"), ADVERSE: explain("ADVERSE") } };
}
