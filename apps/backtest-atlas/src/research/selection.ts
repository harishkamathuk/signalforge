import { STUDIES } from './fixtures';
import { getScenario } from './provider';
import type { ResearchDecision } from './types';
import { parseSelection } from '@/signalforge/selection';

export function resolveStudy(id: string | undefined): string {
  return STUDIES.find((study) => study.id === id)?.id ?? 'btc-momentum-v0';
}

export function resolveScenario(search: { scenario?: string | undefined; profile?: string | undefined; path?: string | undefined }) {
  const legacy = parseSelection(search);
  return getScenario(search.scenario ?? `${legacy.profile.toLowerCase()}-${legacy.path.toLowerCase()}`);
}

export function resolveDecision(decisions: ResearchDecision[], id: string | undefined): ResearchDecision | undefined {
  return decisions.find((decision) => decision.id === id) ?? decisions[0];
}
