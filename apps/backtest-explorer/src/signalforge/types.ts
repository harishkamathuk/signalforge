export type CaseId = "S02" | "S01" | "F1";
export type PricePath = "OHLC" | "OLHC";
export type ExecutionProfile = "REFERENCE" | "ADVERSE";
export type Tone = "positive" | "negative" | "pending" | "neutral";
export type LifecycleState = "CREATED" | "ARMED" | "OPEN" | "CLOSED" | "EXPIRED" | "BLOCKED";

/** A numeric value that may be intentionally unavailable. Never coerce to zero. */
export type Maybe<T> =
  | { kind: "value"; value: T; exact?: string }
  | { kind: "unavailable"; reason: string; availability?: "UNAVAILABLE" | "WITHHELD" | "NOT_APPLICABLE" };

export interface ExplorerCandle {
  time: number; // UTC unix seconds, start of the one-minute bucket
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number | null;
}

export interface FictionalCandle extends ExplorerCandle {
  volume: number;
}

export interface CompletedDecision {
  /** Index of the first one-minute candle of the completed five-minute signal interval. */
  signalStartIndex: number;
  /** Minute bucket index at which the completed five-minute decision becomes actionable. */
  decisionIndex: number;
  decisionTimeUtc: string;
  direction: "Long";
  rawTrigger: Maybe<number>;
  signalStop: Maybe<number>;
}

export interface ScenarioAssumptions {
  path: PricePath;
  profile: ExecutionProfile;
}

export type PriceLevelKind = "trigger" | "signalStop" | "entry" | "stop" | "target" | "exit";

export interface PriceLevel {
  kind: PriceLevelKind;
  label: string;
  price: number;
  /** Whether this is a raw crossing/base price rather than a modeled fill price. */
  basis: "raw" | "modeled";
  fromIndex: number;
  toIndex: number;
}

export interface ModeledEvent {
  state: LifecycleState | "SIGNAL";
  title: string;
  description: string;
  /** One-minute bucket index, or null when not known. Never an intraminute timestamp. */
  bucketIndex: number | null;
  marker?: "crossing" | "entryFill" | "exitFill" | "expiry" | "blocked" | "signal";
  markerPrice?: number;
}

export interface ScenarioOutcome {
  assumptions: ScenarioAssumptions;
  headline: string;
  tone: Tone;
  rMultiple: Maybe<number>;
  outcomeReason: string;
  summary: string;
  lifecycle: LifecycleState[];
  actionable: boolean;
  modeledState: string;
  blockingState?: "ARMED" | "OPEN";
  entry: Maybe<number>;
  stop: Maybe<number>;
  target: Maybe<number>;
  exit: Maybe<number>;
  levels: PriceLevel[];
  events: ModeledEvent[];
}

export interface EvidenceContext {
  tier: "AUTHENTIC_IS";
  priceUnit: "USD" | "SOURCE_QUOTE_UNITS" | "UNAVAILABLE";
  volumeUnit: "CONTRACT_COUNT" | "UNAVAILABLE";
}

export interface ExplorerCase {
  id: CaseId | "APPROVED";
  evidence?: EvidenceContext;
  title: string;
  decision: CompletedDecision;
  candles: ExplorerCandle[];
  explanation: Record<ExecutionProfile, string>;
  outcomes: Record<ExecutionProfile, Record<PricePath, ScenarioOutcome>>;
}

export interface FictionalCase extends ExplorerCase {
  id: CaseId;
  candles: FictionalCandle[];
  evidence?: never;
}
