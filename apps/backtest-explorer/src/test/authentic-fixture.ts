// Invented wire values for tests only; never bundled as a production fallback.
const when = (i: number) => new Date(Date.UTC(2026, 0, 1, 0, i)).toISOString().replace(".000Z", "+00:00");
const saved = (value: string) => ({ status: "SAVED", value });
export function wireFixture() {
  const unavailable = { status: "UNAVAILABLE", reason_code: "NOT_PERSISTED" };
  const withheld = { status: "WITHHELD", reason_code: "NOT_APPROVED" };
  const noFill = { status: "NOT_APPLICABLE", reason_code: "NO_FILL" };
  const closed = {
    membership: "CREATED", state: "CLOSED", reason: "TARGET", terminal_event_bucket: when(7), valid_until_boundary: when(10), strategy_cutoff_boundary: null,
    entry_bucket: when(5), exit_bucket: when(7), entry_price: saved("100.0000"),
    modeled_stop_price: saved("99"), modeled_target_price: saved("101.5"), exit_price: saved("102.2500"), r: saved("2.2500"),
  };
  const expired = { ...closed, state: "EXPIRED", reason: "VALIDITY_WINDOW_END", entry_bucket: null,
    terminal_event_bucket: when(10), exit_bucket: null, entry_price: noFill, modeled_stop_price: saved("99"), modeled_target_price: noFill,
    exit_price: noFill, r: noFill };
  const blocked = { membership: "BLOCKED", state: "BLOCKED", reason: "ACTIVE_SETUP_BLOCKED", blocking_state: "OPEN" };
  return {
    schema: "signalforge-explorer-authentic-is-v1", provenance: "AUTHENTIC_SAVED_IS",
    view_id: "APPROVED_SINGLE_DECISION", certainty: "SCENARIO_CONDITIONED", execution_valid: false, window: "IS",
    decision: { signal_interval_start: when(0), signal_interval_end: when(5), raw_trigger: unavailable,
      signal_stop: unavailable, indicators: unavailable, exact_trace: unavailable },
    units: { price_unit: "SOURCE_QUOTE_UNITS", price_basis: "RAW_TRADED_SOURCE", volume_unit: "UNAVAILABLE" },
    candles: Array.from({ length: 12 }, (_, i) => ({ bucket_start: when(i), open: "100.00", high: "103.00",
      low: "98.00", close: "101.00", volume: null })),
    lanes: {
      REFERENCE_RAW: { BTC_OHLC_PATH_V1: closed, BTC_OLHC_PATH_V1: expired },
      ADVERSE_RAW: { BTC_OHLC_PATH_V1: { ...closed, entry_price: withheld, modeled_stop_price: withheld,
        modeled_target_price: withheld, exit_price: withheld, r: withheld }, BTC_OLHC_PATH_V1: blocked },
    },
  };
}
