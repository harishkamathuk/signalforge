import type { FictionalCase, ScenarioOutcome } from '@/signalforge/types';

export type ResearchValue<T> =
  | { kind: 'value'; value: T }
  | { kind: 'missing' | 'withheld' | 'unavailable' | 'not-applicable'; reason: string };

export type ScenarioId = 'reference-ohlc' | 'reference-olhc' | 'adverse-ohlc' | 'adverse-olhc';
export interface ScenarioDefinition {
  id: ScenarioId;
  label: string;
  profile: 'REFERENCE' | 'ADVERSE';
  path: 'OHLC' | 'OLHC';
}
export interface Study {
  id: string;
  name: string;
  strategy: string;
  version: string;
  instrument: string;
  from: string;
  to: string;
  decisionCount: number;
  source: 'fictional' | 'authentic';
  readiness: 'ready' | 'unavailable';
}
export interface ResearchDecision {
  id: string;
  studyId: string;
  timestamp: string;
  fixture: FictionalCase;
  templateId: string;
}
export interface DecisionFilters {
  query?: string;
  outcome?: string;
  scenario?: ScenarioId;
  from?: string;
  to?: string;
  sort?: string;
}
export interface Inventory {
  scenario: ScenarioId;
  decisions: number;
  created: number;
  completed: number;
  targets: number;
  stops: number;
  expired: number;
  blocked: number;
  modeledR: ResearchValue<number>;
  winRate: ResearchValue<number>;
  profitFactor: ResearchValue<number>;
  drawdown: ResearchValue<number>;
}
export interface ServiceStatus {
  mode: string;
  connection: ResearchValue<string>;
  productionInterface: ResearchValue<string>;
  outOfSample: ResearchValue<string>;
  indicators: ResearchValue<string>;
  inspectionCoverage: ResearchValue<number>;
}
export interface ResearchProvider {
  listStudies(): Promise<Study[]>;
  getInventory(studyId: string): Promise<Inventory[]>;
  listDecisions(studyId: string, filters?: DecisionFilters): Promise<ResearchDecision[]>;
  getDecision(studyId: string, decisionId: string): Promise<ResearchDecision | undefined>;
  getServiceStatus(): Promise<ServiceStatus>;
}
export function scenarioOutcome(decision: ResearchDecision, scenario: ScenarioDefinition): ScenarioOutcome {
  return decision.fixture.outcomes[scenario.profile][scenario.path];
}
