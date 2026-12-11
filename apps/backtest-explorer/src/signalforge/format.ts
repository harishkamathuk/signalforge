import type { ExplorerCandle, Maybe, ScenarioOutcome } from "./types";

const priceFmt = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });

export function formatPrice(v: Maybe<number>): string {
  return v.kind === "value" ? (v.exact ?? priceFmt.format(v.value)) : v.reason;
}

export function formatR(v: Maybe<number>): string {
  if (v.kind === "unavailable") return v.reason;
  if (v.exact !== undefined) return `${v.value > 0 ? "+" : ""}${v.exact}R`;
  const n = v.value;
  const abs = Number.isInteger(Math.abs(n)) ? String(Math.abs(n)) : Math.abs(n).toFixed(1);
  return `${n > 0 ? "+" : n < 0 ? "\u2212" : ""}${abs}R`;
}

export function outcomeValueLabel(
  outcome: ScenarioOutcome,
  field: "entry" | "stop" | "target" | "exit" | "rMultiple",
): string {
  const value = outcome[field];
  if (value.kind === "value") return field === "rMultiple" ? formatR(value) : formatPrice(value);
  if (value.availability) return value.reason;
  if (outcome.lifecycle.includes("BLOCKED")) return "Not applicable";
  if (outcome.lifecycle.includes("EXPIRED")) {
    return field === "stop" || field === "target" ? "Not applicable" : "No fill";
  }
  return "Not specified";
}

export function bucketLabel(candles: ExplorerCandle[], index: number | null): string {
  if (index === null) return "Minute bucket unknown";
  const c = candles[index];
  if (!c) return "Minute bucket unknown";
  const d = new Date(c.time * 1000);
  return `${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")} UTC bucket`;
}
