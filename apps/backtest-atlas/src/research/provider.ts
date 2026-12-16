import { DECISIONS, SCENARIOS, STUDIES } from './fixtures';
import { scenarioOutcome, type DecisionFilters, type Inventory, type ResearchDecision, type ResearchProvider, type ResearchValue, type ScenarioDefinition } from './types';

export function getScenario(id: string | undefined): ScenarioDefinition {
  const found = SCENARIOS.find((s) => s.id === id);
  const fallback = SCENARIOS[0];
  if (!fallback) throw new Error('No registered scenarios');
  return found ?? fallback;
}
export function duration(decision: ResearchDecision, scenario: ScenarioDefinition): ResearchValue<number> {
  const outcome = scenarioOutcome(decision, scenario);
  if (!outcome.lifecycle.includes('OPEN')) return { kind: 'not-applicable', reason: 'No modeled entry' };
  const entry = outcome.events.find((event) => event.marker === 'entryFill');
  const exit = outcome.events.find((event) => event.marker === 'exitFill');
  if (entry?.bucketIndex == null || exit?.bucketIndex == null) return { kind: 'missing', reason: 'Entry or exit bucket missing' };
  if (entry.bucketIndex === exit.bucketIndex) return { kind: 'unavailable', reason: 'Within one minute; ordering assumed' };
  return { kind: 'value', value: exit.bucketIndex - entry.bucketIndex };
}
export function filterDecisions(decisions: ResearchDecision[], filters: DecisionFilters = {}): ResearchDecision[] {
  const scenario = getScenario(filters.scenario);
  const q = filters.query?.trim().toLowerCase() ?? '';
  const matches = decisions.filter((decision) => {
    const outcome = scenarioOutcome(decision, scenario);
    const date = decision.timestamp.slice(0, 10);
    return (!q || `${decision.id} ${date} ${decision.fixture.title}`.toLowerCase().includes(q))
      && (!filters.outcome || filters.outcome === 'all' || outcome.outcomeReason === filters.outcome
        || (filters.outcome === 'EXPIRED' && outcome.lifecycle.includes('EXPIRED')))
      && (!filters.from || date >= filters.from) && (!filters.to || date <= filters.to);
  });
  return matches.toSorted((a, b) => {
    if (filters.sort === 'r' || filters.sort === 'duration') {
      const av = filters.sort === 'r' ? scenarioOutcome(a, scenario).rMultiple : duration(a, scenario);
      const bv = filters.sort === 'r' ? scenarioOutcome(b, scenario).rMultiple : duration(b, scenario);
      if (av.kind === 'value' && bv.kind === 'value') return bv.value - av.value || b.timestamp.localeCompare(a.timestamp);
      if (av.kind === 'value') return -1;
      if (bv.kind === 'value') return 1;
    }
    return filters.sort === 'oldest' ? a.timestamp.localeCompare(b.timestamp) : b.timestamp.localeCompare(a.timestamp);
  });
}
export function buildInventory(decisions: ResearchDecision[], scenario: ScenarioDefinition): Inventory {
  const outcomes = decisions.map((d) => scenarioOutcome(d, scenario));
  const unavailable: ResearchValue<number> = { kind: 'unavailable', reason: 'Not computed · fictional fixtures' };
  return {
    scenario: scenario.id, decisions: decisions.length,
    created: outcomes.filter((o) => o.lifecycle.includes('CREATED')).length,
    completed: outcomes.filter((o) => o.lifecycle.includes('OPEN') && o.lifecycle.includes('CLOSED')).length,
    targets: outcomes.filter((o) => o.outcomeReason === 'TARGET').length,
    stops: outcomes.filter((o) => o.outcomeReason === 'STOP').length,
    expired: outcomes.filter((o) => o.lifecycle.includes('EXPIRED')).length,
    blocked: outcomes.filter((o) => o.outcomeReason === 'BLOCKED').length,
    modeledR: unavailable, winRate: unavailable, profitFactor: unavailable, drawdown: unavailable,
  };
}
export function hasDisagreement(decision: ResearchDecision): boolean {
  return new Set(SCENARIOS.map((s) => scenarioOutcome(decision, s).outcomeReason)).size > 1;
}
export const fixtureProvider: ResearchProvider = {
  listStudies: () => Promise.resolve(STUDIES),
  listDecisions: (studyId, filters) => Promise.resolve(filterDecisions(DECISIONS.filter((d) => d.studyId === studyId), filters)),
  getDecision: (studyId, decisionId) => Promise.resolve(DECISIONS.find((d) => d.studyId === studyId && d.id === decisionId)),
  getInventory: (studyId) => Promise.resolve(SCENARIOS.map((s) => buildInventory(DECISIONS.filter((d) => d.studyId === studyId), s))),
  getServiceStatus: () => Promise.resolve({
    mode: 'Deterministic local fixtures',
    connection: { kind: 'unavailable', reason: 'Authentic WSL data is not connected' },
    productionInterface: { kind: 'unavailable', reason: 'Multi-decision interfaces not implemented' },
    outOfSample: { kind: 'withheld', reason: 'Reserved out-of-sample data excluded' },
    indicators: { kind: 'missing', reason: 'Indicator series not supplied in fixtures' },
    inspectionCoverage: { kind: 'value', value: DECISIONS.length },
  }),
};
