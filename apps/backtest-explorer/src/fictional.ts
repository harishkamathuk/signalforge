export const paths = ['high-first', 'low-first'] as const
export type Path = (typeof paths)[number]
export type Profile = 'reference' | 'adverse'
export type CaseId = 'S02' | 'S01' | 'F1'

export const pathLabels = {
  'high-first': { title: 'High before low', id: 'BTC_OHLC_PATH_V1' },
  'low-first': { title: 'Low before high', id: 'BTC_OLHC_PATH_V1' },
} as const

export const profileLabels = {
  reference: { title: 'Reference', id: 'REFERENCE_RAW' },
  adverse: { title: 'Adverse', id: 'ADVERSE_RAW' },
} as const

export type PriceLevel = 'entry' | 'stop' | 'target' | 'exit'

export interface CompletedDecision {
  readonly intervalEnd: string
}

export interface ModeledEvent {
  readonly label: string
  readonly description: string
  readonly minuteBucket?: string
}

export interface ScenarioOutcome {
  readonly headline: string
  readonly summary: string
  readonly tone: 'gain' | 'loss' | 'expiry' | 'blocked'
  readonly membership: 'CREATED' | 'BLOCKED'
  readonly state: 'CLOSED' | 'EXPIRED' | 'BLOCKED'
  readonly economics:
    | { readonly kind: 'specified'; readonly r: number; readonly levels: Readonly<Partial<Record<PriceLevel, number>>> }
    | { readonly kind: 'no-fill' }
    | { readonly kind: 'unspecified' }
  readonly events: readonly ModeledEvent[]
}

interface ScenarioAssumptions {
  readonly explanation: string
  readonly outcomes: Readonly<Record<Path, ScenarioOutcome>>
}

export interface FictionalCase {
  readonly id: CaseId
  readonly title: string
  readonly decision: CompletedDecision
  readonly profiles: Readonly<Record<Profile, ScenarioAssumptions>>
}

const armed = { label: 'Armed', description: 'The setup began waiting for entry.' }
const filled = { label: 'Modeled entry', description: 'The modeled fill opened the position.' }

const target: ScenarioOutcome = {
  headline: 'Target hit',
  summary: 'The modeled position reached its target first.',
  tone: 'gain',
  membership: 'CREATED',
  state: 'CLOSED',
  economics: { kind: 'specified', r: 1.5, levels: { entry: 90500, stop: 89500, target: 92000, exit: 92000 } },
  events: [armed, filled, { label: 'Target hit', description: 'The modeled exit closed the position at its target.' }],
}

const stop: ScenarioOutcome = {
  headline: 'Stopped out',
  summary: 'The modeled position reached its stop first.',
  tone: 'loss',
  membership: 'CREATED',
  state: 'CLOSED',
  economics: { kind: 'specified', r: -1, levels: { entry: 90500, stop: 89500, target: 92000, exit: 89500 } },
  events: [armed, filled, { label: 'Stopped out', description: 'The modeled exit closed the position at its stop.' }],
}

const enteredThenStopped: ScenarioOutcome = {
  ...stop,
  headline: 'Entered, then stopped out',
  summary: 'The entry condition was reached before the stop.',
  economics: { kind: 'specified', r: -1, levels: { entry: 90490.4, exit: 89500 } },
}

const invalidated: ScenarioOutcome = {
  headline: 'Invalidated before entry',
  summary: 'The setup was invalidated while it was waiting for entry.',
  tone: 'expiry',
  membership: 'CREATED',
  state: 'EXPIRED',
  economics: { kind: 'no-fill' },
  events: [
    armed,
    { label: 'Invalidated', description: 'The invalidation condition occurred before entry.' },
    { label: 'Expired unfilled', description: 'The setup expired without a modeled trade.' },
  ],
}

const expired: ScenarioOutcome = {
  headline: 'Expired without entry',
  summary: 'The second setup was created and reached its validity boundary unfilled.',
  tone: 'expiry',
  membership: 'CREATED',
  state: 'EXPIRED',
  economics: { kind: 'no-fill' },
  events: [
    { label: 'Second setup armed', description: 'The second opportunity was created and waited for entry.' },
    { label: 'Expired unfilled', description: 'The validity window ended before any modeled fill.' },
  ],
}

const blocked: ScenarioOutcome = {
  headline: 'Blocked by earlier OPEN setup',
  summary: 'An earlier position was still OPEN, so the second opportunity was never created.',
  tone: 'blocked',
  membership: 'BLOCKED',
  state: 'BLOCKED',
  economics: { kind: 'no-fill' },
  events: [
    { label: 'Blocked', description: 'The earlier OPEN position prevented creation of a second opportunity.' },
  ],
}

function withoutAdversePrices(outcome: ScenarioOutcome): ScenarioOutcome {
  return { ...outcome, economics: { kind: 'unspecified' } }
}

const adverseNote = 'Adverse execution assumptions affect modeled fills and returns. The prototype does not specify those numerical adjustments.'

// Decision times are illustrative UTC examples for this fictional frontend.
// The specification supplies no event-minute buckets, so the mock timeline omits them.
export const fictionalCases: Readonly<Record<CaseId, FictionalCase>> = {
  S02: {
    id: 'S02',
    title: 'Same setup, different exit',
    decision: { intervalEnd: '2025-11-03T23:50:00Z' },
    profiles: {
      reference: {
        explanation: 'Both paths use the same fictional one-minute candles. When the high comes first, the modeled position reaches its target. When the low comes first, it reaches its stop.',
        outcomes: { 'high-first': target, 'low-first': stop },
      },
      adverse: {
        explanation: `The modeled position still hits the target under high before low and the stop under low before high. ${adverseNote}`,
        outcomes: { 'high-first': withoutAdversePrices(target), 'low-first': withoutAdversePrices(stop) },
      },
    },
  },
  S01: {
    id: 'S01',
    title: 'Entry versus invalidation',
    decision: { intervalEnd: '2025-11-03T23:50:00Z' },
    profiles: {
      reference: {
        explanation: 'High before low reaches the entry condition first, and the position later stops out. Low before high invalidates the setup while it is still ARMED, so it expires unfilled with no trade return.',
        outcomes: { 'high-first': enteredThenStopped, 'low-first': invalidated },
      },
      adverse: {
        explanation: `High before low still enters and stops out. Low before high still invalidates before entry. ${adverseNote}`,
        outcomes: { 'high-first': withoutAdversePrices(enteredThenStopped), 'low-first': invalidated },
      },
    },
  },
  F1: {
    id: 'F1',
    title: 'Earlier setup blocks a second opportunity',
    decision: { intervalEnd: '2025-11-03T23:55:00Z' },
    profiles: {
      reference: {
        explanation: 'With reference execution, the second opportunity is created under either assumed path. In both views it reaches the validity boundary before entry and expires unfilled.',
        outcomes: { 'high-first': expired, 'low-first': expired },
      },
      adverse: {
        explanation: 'Under both adverse paths, an earlier fictional position is still OPEN at the second decision. That active position prevents a second opportunity from being created, so there is no second trade or return.',
        outcomes: { 'high-first': blocked, 'low-first': blocked },
      },
    },
  },
}
