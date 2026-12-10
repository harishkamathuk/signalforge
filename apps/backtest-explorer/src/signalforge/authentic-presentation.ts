import { z } from "zod";
import type { ExplorerCase, ExecutionProfile, PricePath, Maybe, ModeledEvent, PriceLevel, ScenarioOutcome } from "./types";

const start = Date.parse("2025-10-31T00:00:00Z");
const end = Date.parse("2026-07-01T00:00:00Z");
const minute = 60_000;
const bucket = z.string().regex(/^\d{4}-\d\d-\d\dT\d\d:\d\d:00\+00:00$/).refine((value) => {
  const ms = Date.parse(value);
  return ms >= start && ms < end && new Date(ms).toISOString().replace(".000Z", "+00:00") === value;
});
const decimal = z.string().max(84).regex(/^-?\d+(?:\.\d+)?$/).refine((value) =>
  value.trim() === value && Number.isFinite(Number(value)) && (Number(value) !== 0 || /^-?0+(?:\.0+)?$/.test(value)));
const price = decimal.refine((value) => Number(value) > 0);
// Compare exact positive decimal strings before converting to chart coordinates.
function greater(a: string, b: string): boolean {
  const [ai = "0", af = ""] = a.split(".");
  const [bi = "0", bf = ""] = b.split(".");
  const scale = Math.max(af.length, bf.length);
  return BigInt(ai + af.padEnd(scale, "0")) > BigInt(bi + bf.padEnd(scale, "0"));
}
const unavailable = z.strictObject({ status: z.literal("UNAVAILABLE"), reason_code: z.enum(["NOT_PERSISTED", "UNSUPPORTED"]) });
const withheld = z.strictObject({ status: z.literal("WITHHELD"), reason_code: z.enum(["NOT_APPROVED", "BOUNDARY_CENSORED"]) });
const notApplicable = z.strictObject({ status: z.literal("NOT_APPLICABLE"), reason_code: z.enum(["NO_FILL", "NOT_CREATED"]) });
const value = z.discriminatedUnion("status", [z.strictObject({ status: z.literal("SAVED"), value: decimal }), unavailable, withheld, notApplicable]);
const blocked = z.strictObject({
  membership: z.literal("BLOCKED"), state: z.literal("BLOCKED"), reason: z.literal("ACTIVE_SETUP_BLOCKED"),
  blocking_state: z.enum(["OPEN", "ARMED"]),
});
const created = z.strictObject({
  membership: z.literal("CREATED"), state: z.enum(["CLOSED", "EXPIRED"]),
  reason: z.enum(["STOP", "TARGET", "PRE_ENTRY_INVALIDATION", "VALIDITY_WINDOW_END"]),
  terminal_event_bucket: bucket, valid_until_boundary: bucket, strategy_cutoff_boundary: bucket.nullable(),
  entry_bucket: bucket.nullable(), exit_bucket: bucket.nullable(),
  entry_price: value, modeled_stop_price: value, modeled_target_price: value, exit_price: value, r: value,
});
const lane = z.discriminatedUnion("membership", [created, blocked]);
const paths = z.strictObject({ BTC_OHLC_PATH_V1: lane, BTC_OLHC_PATH_V1: lane });
export const authenticSchema = z.strictObject({
  schema: z.literal("signalforge-explorer-authentic-is-v1"),
  provenance: z.literal("AUTHENTIC_SAVED_IS"), view_id: z.literal("APPROVED_SINGLE_DECISION"),
  certainty: z.literal("SCENARIO_CONDITIONED"), execution_valid: z.literal(false), window: z.literal("IS"),
  decision: z.strictObject({
    signal_interval_start: bucket, signal_interval_end: bucket,
    raw_trigger: unavailable, signal_stop: unavailable, indicators: unavailable, exact_trace: unavailable,
  }),
  units: z.strictObject({
    price_unit: z.enum(["USD", "SOURCE_QUOTE_UNITS", "UNAVAILABLE"]), price_basis: z.literal("RAW_TRADED_SOURCE"),
    volume_unit: z.enum(["CONTRACT_COUNT", "UNAVAILABLE"]),
  }),
  candles: z.array(z.strictObject({
    bucket_start: bucket, open: price, high: price, low: price, close: price,
    volume: z.number().int().nonnegative().max(Number.MAX_SAFE_INTEGER).nullable(),
  })).min(6).max(120),
  lanes: z.strictObject({ REFERENCE_RAW: paths, ADVERSE_RAW: paths }),
});

function reject(): never { throw new Error("Authentic evidence unavailable."); }

type WireValue = z.infer<typeof value>;
type Lane = z.infer<typeof lane>;
function amount(input: WireValue): Maybe<number> {
  if (input.status === "SAVED") return { kind: "value", value: Number(input.value), exact: input.value };
  const reason = input.status === "WITHHELD" ? "Withheld — not approved"
    : input.status === "NOT_APPLICABLE" ? (input.reason_code === "NO_FILL" ? "No fill" : "Not applicable")
    : "Unavailable — not persisted or supported";
  return { kind: "unavailable", reason, availability: input.status };
}
const missing: Maybe<number> = { kind: "unavailable", reason: "Unavailable — not persisted", availability: "UNAVAILABLE" };
const notCreated: Maybe<number> = { kind: "unavailable", reason: "Not applicable", availability: "NOT_APPLICABLE" };

function mapLane(row: Lane, path: PricePath, profile: ExecutionProfile, decisionIndex: number,
  indexOf: (bucket: string) => number): ScenarioOutcome {
  const assumptions = { path, profile };
  const signal: ModeledEvent = { state: "SIGNAL", title: "Completed five-minute decision",
    description: "The same admitted saved decision is shared across the four lanes.",
    bucketIndex: decisionIndex, marker: "signal" };
  const armed: ModeledEvent = { state: "ARMED", title: "ARMED",
    description: "Created and awaiting entry. Exact arming time is unavailable.", bucketIndex: null };
  if (row.membership === "BLOCKED") return {
    assumptions, headline: `Blocked by earlier ${row.blocking_state} setup`, tone: "neutral",
    rMultiple: notCreated, outcomeReason: row.reason, summary: "Earlier saved setup prevented creation.",
    lifecycle: ["BLOCKED"], actionable: true, modeledState: "BLOCKED — not created",
    blockingState: row.blocking_state, entry: notCreated, stop: notCreated, target: notCreated,
    exit: notCreated, levels: [], events: [signal, { state: "BLOCKED", title: "BLOCKED",
      description: "No second opportunity or fill was created.", bucketIndex: decisionIndex, marker: "blocked" }],
  };
  const terminal = indexOf(row.terminal_event_bucket);
  if (terminal < decisionIndex) reject();
  const decisionAt = Date.parse(row.terminal_event_bucket) - (terminal - decisionIndex) * minute;
  const valid = Date.parse(row.valid_until_boundary);
  const cutoff = row.strategy_cutoff_boundary === null ? Infinity : Date.parse(row.strategy_cutoff_boundary);
  const terminalAt = Date.parse(row.terminal_event_bucket);
  if (valid < decisionAt || valid % (5 * minute)) reject();
  indexOf(row.valid_until_boundary);
  if (row.strategy_cutoff_boundary !== null) indexOf(row.strategy_cutoff_boundary);
  const values = [row.entry_price, row.modeled_stop_price, row.modeled_target_price, row.exit_price, row.r];
  if (row.state === "EXPIRED") {
    if (!["PRE_ENTRY_INVALIDATION", "VALIDITY_WINDOW_END"].includes(row.reason)
      || row.entry_bucket !== null || row.exit_bucket !== null
      || [row.entry_price, row.exit_price, row.r].some((v) => v.status !== "WITHHELD" && (v.status !== "NOT_APPLICABLE" || v.reason_code !== "NO_FILL"))
      || row.modeled_stop_price.status === "NOT_APPLICABLE"
      || (row.modeled_target_price.status === "NOT_APPLICABLE" && row.modeled_target_price.reason_code !== "NO_FILL")
      || (row.reason === "VALIDITY_WINDOW_END" ? terminalAt < valid : terminalAt >= valid || terminalAt >= cutoff)) reject();
    for (const v of [row.modeled_stop_price, row.modeled_target_price]) if (v.status === "SAVED" && Number(v.value) <= 0) reject();
    const headline = row.reason === "PRE_ENTRY_INVALIDATION" ? "Invalidated before entry" : "Expired without entry";
    return { assumptions, headline, tone: "pending", rMultiple: amount(row.r), outcomeReason: row.reason,
      summary: "The saved opportunity ended without a modeled fill.", lifecycle: ["CREATED", "ARMED", "EXPIRED"],
      actionable: true, modeledState: "EXPIRED (unfilled)", entry: amount(row.entry_price), stop: amount(row.modeled_stop_price),
      target: amount(row.modeled_target_price), exit: amount(row.exit_price), levels: [], events: [signal, armed, { state: "EXPIRED",
        title: headline, description: "No modeled fill or gross modeled R exists.",
        bucketIndex: terminal, marker: "expiry" }] };
  }
  if (!["STOP", "TARGET"].includes(row.reason) || row.entry_bucket === null
    || row.exit_bucket !== row.terminal_event_bucket || values.some((v) => v.status === "NOT_APPLICABLE")) reject();
  for (const v of values.slice(0, 4)) if (v.status === "SAVED" && Number(v.value) <= 0) reject();
  const entryIndex = indexOf(row.entry_bucket), exitIndex = terminal;
  if (entryIndex < decisionIndex || entryIndex > exitIndex || Date.parse(row.entry_bucket) >= valid || Date.parse(row.entry_bucket) >= cutoff) reject();
  const entry = amount(row.entry_price), stop = amount(row.modeled_stop_price), target = amount(row.modeled_target_price);
  const exit = amount(row.exit_price), rMultiple = amount(row.r);
  const levels: PriceLevel[] = [];
  if (entryIndex < exitIndex) {
    for (const [kind, label, v] of [["entry", "Modeled entry", entry], ["stop", "Modeled stop", stop],
      ["target", "Modeled target", target]] as const) {
      if (v.kind === "value") levels.push({ kind, label, price: v.value, basis: "modeled", fromIndex: entryIndex, toIndex: exitIndex });
    }
  }
  const headline = row.reason === "TARGET" ? "Modeled target exit" : "Modeled stop exit";
  return {
    assumptions, headline, tone: rMultiple.kind === "value" ? rMultiple.value > 0 ? "positive" : rMultiple.value < 0 ? "negative" : "neutral" : "neutral",
    rMultiple, outcomeReason: row.reason, summary: `Saved ${row.reason.toLowerCase()} lifecycle; exact crossing or opening-gap base is unavailable.`,
    lifecycle: ["CREATED", "ARMED", "OPEN", "CLOSED"], actionable: true, modeledState: `CLOSED (${row.reason})`,
    entry, stop, target, exit, levels,
    events: [signal, armed, { state: "OPEN", title: "Modeled entry → OPEN",
      description: "Saved entry bucket; fill price only if approved.", bucketIndex: entryIndex,
      ...(entry.kind === "value" && { marker: "entryFill", markerPrice: entry.value }) },
    { state: "CLOSED", title: headline + " → CLOSED", description: "Saved exit bucket; no observed fill.",
      bucketIndex: exitIndex, ...(exit.kind === "value" && { marker: "exitFill", markerPrice: exit.value }) }],
  };
}

export function admitAuthenticPresentation(input: unknown): ExplorerCase {
  const parsed = authenticSchema.safeParse(input);
  if (!parsed.success) reject();
  const view = parsed.data;
  const index = new Map<number, number>();
  const candles = view.candles.map((c, i) => {
    const time = Date.parse(c.bucket_start);
    const prior = view.candles[i - 1];
    const open = Number(c.open), high = Number(c.high), low = Number(c.low), close = Number(c.close);
    if ((prior && Date.parse(prior.bucket_start) + minute !== time)
      || greater(c.low, c.open) || greater(c.low, c.close)
      || greater(c.open, c.high) || greater(c.close, c.high)
      || (c.volume === null) !== (view.units.volume_unit === "UNAVAILABLE")) reject();
    index.set(time, i);
    return { time: time / 1000, open, high, low, close, volume: c.volume };
  });
  const indexOf = (when: string) => index.get(Date.parse(when)) ?? reject();
  const signalStartIndex = indexOf(view.decision.signal_interval_start), decisionIndex = indexOf(view.decision.signal_interval_end);
  if (decisionIndex - signalStartIndex !== 5 || Date.parse(view.decision.signal_interval_end) % (5 * minute)) reject();
  const outcomes = {
    REFERENCE: { OHLC: mapLane(view.lanes.REFERENCE_RAW.BTC_OHLC_PATH_V1, "OHLC", "REFERENCE", decisionIndex, indexOf),
      OLHC: mapLane(view.lanes.REFERENCE_RAW.BTC_OLHC_PATH_V1, "OLHC", "REFERENCE", decisionIndex, indexOf) },
    ADVERSE: { OHLC: mapLane(view.lanes.ADVERSE_RAW.BTC_OHLC_PATH_V1, "OHLC", "ADVERSE", decisionIndex, indexOf),
      OLHC: mapLane(view.lanes.ADVERSE_RAW.BTC_OLHC_PATH_V1, "OLHC", "ADVERSE", decisionIndex, indexOf) },
  };
  const explain = (p: ExecutionProfile) => `High before low: ${outcomes[p].OHLC.summary} Low before high: ${outcomes[p].OLHC.summary} No observed fills or executable profitability are implied.`;
  return {
    id: "APPROVED", title: "One approved IS decision", evidence: {
      tier: "AUTHENTIC_IS", priceUnit: view.units.price_unit, volumeUnit: view.units.volume_unit,
    }, candles, outcomes,
    decision: { signalStartIndex, decisionIndex, decisionTimeUtc: view.decision.signal_interval_end,
      direction: "Long", rawTrigger: missing, signalStop: missing },
    explanation: { REFERENCE: explain("REFERENCE"), ADVERSE: explain("ADVERSE") },
  };
}
