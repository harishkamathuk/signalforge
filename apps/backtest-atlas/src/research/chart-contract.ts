import { schema as z } from '@/lib/csp-validation';
import type { infer as Infer } from 'zod';
import type { Decision } from './connected-contract';

const start = Date.parse("2025-10-31T00:00:00Z");
const end = Date.parse("2026-07-01T00:00:00Z");
const minute = 60_000;
const bucket = z.string().regex(/^\d{4}-\d\d-\d\dT\d\d:\d\d:00\+00:00$/).refine((value) => {
  const ms = Date.parse(value);
  return ms >= start && ms < end && new Date(ms).toISOString().replace(".000Z", "+00:00") === value;
});
const decimal = /^\d+(?:\.\d+)?$/;
const price = z.string().max(84).regex(decimal).refine(s => /[1-9]/.test(s));
// Compare exact positive decimal strings before converting to chart coordinates.
export function greater(a: string, b: string): boolean {
  const [ai = "0", af = ""] = a.split(".");
  const [bi = "0", bf = ""] = b.split(".");
  // Refinements can still run after a failed Zod pattern or length check.
  if (a.length > 84 || b.length > 84 || !decimal.test(a) || !decimal.test(b)) return true;
  const scale = Math.max(af.length, bf.length);
  return BigInt(ai + af.padEnd(scale, "0")) > BigInt(bi + bf.padEnd(scale, "0"));
}
const unavailable = z.strictObject({ status: z.literal("UNAVAILABLE"), reason_code: z.enum(["NOT_PERSISTED", "UNSUPPORTED"]) });
const unavailableR = z.strictObject({ status: z.literal("UNAVAILABLE"), reason_code: z.enum(["NOT_PERSISTED", "NOT_RECORDED", "UNSUPPORTED"]) });
const withheld = z.strictObject({ status: z.literal("WITHHELD"), reason_code: z.enum(["NOT_APPROVED", "BOUNDARY_CENSORED"]) });
const notApplicable = z.strictObject({ status: z.literal("NOT_APPLICABLE"), reason_code: z.enum(["NO_FILL", "NOT_CREATED"]) });
const rDecimal = z.string().max(2048).regex(/^[+-]?\d+(?:\.\d+)?(?:[Ee][+-]?\d+)?$/);
const value = z.discriminatedUnion("status", [z.strictObject({ status: z.literal("SAVED"), value: price }), unavailable, withheld, notApplicable]);
const rValue = z.discriminatedUnion("status", [z.strictObject({ status: z.literal("SAVED"), value: rDecimal }), unavailableR, withheld, notApplicable]);
const blocked = z.strictObject({
  membership: z.literal("BLOCKED"), state: z.literal("BLOCKED"), reason: z.literal("ACTIVE_SETUP_BLOCKED"),
  blocking_state: z.enum(["OPEN", "ARMED"]),
});
const created = z.strictObject({
  membership: z.literal("CREATED"), state: z.enum(["CLOSED", "EXPIRED"]),
  reason: z.enum(["STOP", "TARGET", "PRE_ENTRY_INVALIDATION", "VALIDITY_WINDOW_END"]),
  terminal_event_bucket: bucket, valid_until_boundary: bucket, strategy_cutoff_boundary: bucket.nullable(),
  entry_bucket: bucket.nullable(), exit_bucket: bucket.nullable(),
  entry_price: value, modeled_stop_price: value, modeled_target_price: value, exit_price: value, r: rValue,
});
const lane = z.discriminatedUnion("membership", [created, blocked]);
const paths = z.strictObject({ BTC_OHLC_PATH_V1: lane, BTC_OLHC_PATH_V1: lane });
const viewSchema = z.strictObject({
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

export type ChartView = Infer<typeof viewSchema>;
export type Lane = Infer<typeof lane>;
export type PriceField = Infer<typeof value>;
export type RField = Infer<typeof rValue>;
export type Mode = 'FICTIONAL' | 'AUTHENTIC';

function lifecycle(row: Lane, times: Set<string>, decision: number, population = false) {
  if (row.membership === 'BLOCKED') return true;
  const valid = Date.parse(row.valid_until_boundary);
  const cutoff = row.strategy_cutoff_boundary ? Date.parse(row.strategy_cutoff_boundary) : Infinity;
  const terminal = Date.parse(row.terminal_event_bucket);
  if (valid !== decision + 5 * minute || terminal < decision ||
      (population ? [row.entry_bucket, row.exit_bucket,
        row.reason === 'VALIDITY_WINDOW_END' ? null : row.terminal_event_bucket]
        : [row.valid_until_boundary, row.strategy_cutoff_boundary, row.terminal_event_bucket,
          row.entry_bucket, row.exit_bucket]).some(t => t !== null && !times.has(t))) return false;
  const fills = [row.entry_price, row.modeled_target_price, row.exit_price];
  if (row.modeled_stop_price.status === 'NOT_APPLICABLE') return false;
  if (row.state === 'EXPIRED') {
    return row.entry_bucket === null && row.exit_bucket === null &&
      row.r.status !== 'SAVED' &&
      fills.every(v => v.status === 'WITHHELD' || (v.status === 'NOT_APPLICABLE' && v.reason_code === 'NO_FILL')) &&
      ((row.reason === 'VALIDITY_WINDOW_END' && terminal === valid && cutoff >= valid) ||
       (row.reason === 'PRE_ENTRY_INVALIDATION' && terminal < valid && terminal < cutoff));
  }
  if (!row.entry_bucket || row.exit_bucket !== row.terminal_event_bucket) return false;
  const entry = Date.parse(row.entry_bucket);
  return (row.reason === 'STOP' || row.reason === 'TARGET') && entry >= decision &&
    entry <= terminal && entry < valid && entry < cutoff &&
    row.r.status !== 'NOT_APPLICABLE' &&
    fills.every(v => v.status !== 'NOT_APPLICABLE');
}

function consistent(view: ChartView, population = false) {
  const { candles, decision, units } = view;
  const times = new Set(candles.map(c => c.bucket_start));
  const at = Date.parse(decision.signal_interval_end);
  if (population) {
    let right = at + minute;
    for (const group of Object.values(view.lanes)) for (const row of Object.values(group)) {
      if (row.membership === 'CREATED') right = Math.max(right,
        Date.parse(row.terminal_event_bucket) + (row.reason === 'VALIDITY_WINDOW_END' ? 0 : minute));
    }
    if (at % (5 * minute) || Date.parse(candles[0]!.bucket_start) !== at - 5 * minute ||
        Date.parse(candles.at(-1)!.bucket_start) + minute !== right || right > end) return false;
  }
  return at - Date.parse(decision.signal_interval_start) === 5 * minute &&
    times.has(decision.signal_interval_start) && times.has(decision.signal_interval_end) &&
    candles.every((c, i) => {
      const previous = candles[i - 1];
      return (!previous || Date.parse(c.bucket_start) - Date.parse(previous.bucket_start) === minute)
        && (c.volume === null) === (units.volume_unit === 'UNAVAILABLE')
        && [c.open, c.close].every(p => !greater(c.low, p) && !greater(p, c.high));
    }) && Object.values(view.lanes).every(group => Object.values(group).every(row => lifecycle(row, times, at, population)));
}

const common = {
  schema: z.literal('sf-research-chart-v1'), data_mode: z.enum(['FICTIONAL', 'AUTHENTIC']),
  execution_valid: z.literal(false), certainty: z.literal('SCENARIO_CONDITIONED'), window: z.literal('IS'),
  study_id: z.string().regex(/^[a-z][a-z0-9-]{0,63}$/),
};
const representativeCapability = z.strictObject({
  ...common, ready: z.literal(true), chart_supported: z.literal(true), cache_ttl_ms: z.literal(0),
});
const representativePacket = z.strictObject({
  ...common, decision_id: z.string(),
  chart: z.discriminatedUnion('status', [unavailable, z.strictObject({
    status: z.literal('AVAILABLE'), view: viewSchema.refine(view => consistent(view)),
  })]),
}).refine(p => p.chart.status !== 'AVAILABLE' || p.chart.view.decision.signal_interval_end === p.decision_id);
// An explicit fictional schema cannot promote the proposed scientific verdict
// or relax the accepted representative decoder by fallback.
const boundary = z.string().regex(/^\d{4}-\d\d-\d\dT\d\d:\d\d:00\+00:00$/).refine(value => {
  const ms = Date.parse(value);
  return Number.isFinite(ms) && new Date(ms).toISOString().replace('.000Z', '+00:00') === value;
});
const populationCreated = created.extend({ terminal_event_bucket: boundary,
  valid_until_boundary: boundary, strategy_cutoff_boundary: boundary.nullable() });
const populationLane = z.discriminatedUnion('membership', [populationCreated, blocked]);
const populationPaths = z.strictObject({ BTC_OHLC_PATH_V1: populationLane, BTC_OLHC_PATH_V1: populationLane });
const populationView = viewSchema.extend({ lanes: z.strictObject({
  REFERENCE_RAW: populationPaths, ADVERSE_RAW: populationPaths,
}) }).refine(view => consistent(view, true));
export const populationAssurance = z.strictObject({
  contract: z.literal('sf367-population-v1'), adoption: z.literal('PROPOSED'),
  verification: z.literal('FICTIONAL_INTEGRATED_REVIEW_ONLY'),
  oos_economic_consistency: z.literal('NOT_VERIFIED'), full_window_r_reconciliation: z.literal('NOT_VERIFIED'),
  oos: z.literal('SEALED'), execution_valid: z.literal(false),
});
const populationCommon = { ...common, schema: z.literal('sf-research-chart-population-v1'),
  data_mode: z.literal('FICTIONAL'), assurance: populationAssurance };
// Authentic population is a separate, non-operative scientific proposal.
// A valid packet does not constitute authentic qualification or bulk authority.
export const authenticPopulationAssurance = z.strictObject({
  contract: z.literal('sf367-authentic-population-v1'), adoption: z.literal('PROPOSED'),
  verification: z.literal('AUTHENTIC_POPULATION_NOT_VERIFIED'),
  oos_economic_consistency: z.literal('NOT_VERIFIED'), full_window_r_reconciliation: z.literal('NOT_VERIFIED'),
  oos: z.literal('SEALED'), execution_valid: z.literal(false),
});
const authenticPopulationCommon = { ...common, schema: z.literal('sf-research-chart-population-v1'),
  data_mode: z.literal('AUTHENTIC'), assurance: authenticPopulationAssurance };
const populationCapability = (fields: typeof populationCommon | typeof authenticPopulationCommon) =>
  z.strictObject({ ...fields, ready: z.literal(true), chart_supported: z.literal(true), cache_ttl_ms: z.literal(0) });
const populationPacket = (fields: typeof populationCommon | typeof authenticPopulationCommon) =>
  z.strictObject({
    ...fields, decision_id: z.string(), chart: z.discriminatedUnion('status', [unavailable,
      z.strictObject({ status: z.literal('AVAILABLE'), view: populationView })]),
  }).refine(p => p.chart.status !== 'AVAILABLE' || p.chart.view.decision.signal_interval_end === p.decision_id);
export const capability = z.union([
  representativeCapability, populationCapability(populationCommon),
  populationCapability(authenticPopulationCommon),
]);
export const chartPacket = z.union([
  representativePacket, populationPacket(populationCommon),
  populationPacket(authenticPopulationCommon),
]);
export type Chart = Infer<typeof chartPacket>['chart'];

export function agrees(chart: Chart, decision: Decision, population = false) {
  const unsupported = Date.parse(decision.decision_id) === end ||
    decision.scenarios.some(s => s.category === 'CENSORED' || s.category === 'UNSUPPORTED');
  if (chart.status === 'UNAVAILABLE') return population && !unsupported || chart.reason_code === (unsupported ? 'UNSUPPORTED' : 'NOT_PERSISTED');
  return !unsupported && chart.view.decision.signal_interval_end === decision.decision_id &&
    decision.scenarios.every(s => {
      const row = chart.view.lanes[s.profile][s.path];
      return row.membership === s.membership && (row.state === 'CLOSED' ? row.reason : row.state) === s.category;
    });
}
