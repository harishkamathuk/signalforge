import { capability, chartPacket, type Mode } from './chart-contract';
import { z } from 'zod';

// SF366 v1 is categorical. Never adapt these responses into FictionalCase.
export const paths = ['BTC_OHLC_PATH_V1', 'BTC_OLHC_PATH_V1'] as const;
export const profiles = ['REFERENCE_RAW', 'ADVERSE_RAW'] as const;
export const categories = ['BLOCKED', 'TARGET', 'STOP', 'EXPIRED', 'CENSORED', 'UNSUPPORTED'] as const;
export const start = '2025-10-31T00:00:00+00:00';
export const end = '2026-07-01T00:00:00+00:00';
export const aliasSchema = z.string().regex(/^[a-z][a-z0-9-]{0,63}$/);
const count = z.number().int().nonnegative().max(Number.MAX_SAFE_INTEGER);
const path = z.enum(paths);
const profile = z.enum(profiles);
const category = z.enum(categories);
const laneKey = z.strictObject({ path, profile });
const outcome = laneKey.extend({ category, membership: z.enum(['CREATED', 'BLOCKED']) }).refine(
  v => (v.category === 'BLOCKED') === (v.membership === 'BLOCKED'),
);
function uniqueLanes(values: { path: string; profile: string }[]) {
  return values.length === 4 && new Set(values.map(v => v.path + '/' + v.profile)).size === 4;
}
export function canonicalDecision(value: string) {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:00\+00:00$/.test(value)) return false;
  const ms = Date.parse(value);
  return Number.isFinite(ms) && ms % 300000 === 0 && value > start && value <= end
    && new Date(ms).toISOString().replace('.000Z', '+00:00') === value;
}
const decisionId = z.string().refine(canonicalDecision);
export const decisionSchema = z.strictObject({
  decision_id: decisionId, decision_end_utc: decisionId,
  scenarios: z.array(outcome).refine(uniqueLanes),
}).refine(v => v.decision_id === v.decision_end_utc
  && (v.decision_id !== end || v.scenarios.every(s => s.category === 'BLOCKED' || s.category === 'CENSORED')));
const envelope = {
  schema: z.literal('sf-research-api-v1'), data_mode: z.enum(['FICTIONAL','AUTHENTIC']),
  execution_valid: z.literal(false), certainty: z.literal('SCENARIO_CONDITIONED'), window: z.literal('IS'),
};
const notPersisted = z.strictObject({ status: z.literal('UNAVAILABLE'), reason_code: z.literal('NOT_PERSISTED') });
const readySchema = z.strictObject({ schema: z.literal('sf335-backend-ready-v1') });
const statusSchema = z.strictObject({
  ...envelope, ready: z.literal(true), chart: z.literal(false), economics: z.literal(false),
  max_page_size: z.literal(100), sort: z.tuple([z.literal('newest'), z.literal('oldest')]), cache_ttl_ms: z.literal(0),
});
const catalogSchema = z.strictObject({
  ...envelope, studies: z.tuple([z.strictObject({
    study_id: aliasSchema, is_start: z.literal(start), is_end: z.literal(end), unique_actionable: count,
    strategy_id: z.literal('btc_momentum_baseline_v0').nullable(), strategy_version: z.literal('0.1.0-experimental').nullable(),
    scenarios: z.array(laneKey).refine(uniqueLanes), metadata_availability: notPersisted,
  })]),
});
const laneInventory = laneKey.extend({
  actionable: count, created: count, completed_modeled: count,
  blocked: count, target: count, stop: count, expired: count, censored: count, unsupported: count,
}).refine(v => v.created === v.actionable - v.blocked && v.completed_modeled === v.target + v.stop
  && v.actionable === v.blocked + v.target + v.stop + v.expired + v.censored + v.unsupported);
const inventorySchema = z.strictObject({
  ...envelope, study_id: aliasSchema, inventory: z.strictObject({
    schema: z.literal('sf335-research-inventory-v1'), window: z.literal('IS'),
    execution_valid: z.literal(false), certainty: z.literal('SCENARIO_CONDITIONED'),
    unique_actionable: count, lifecycle_candidates_not_chart_qualified: count, exact_split_decisions: count.max(1),
    scenarios: z.array(laneInventory).refine(uniqueLanes),
  }).refine(v => v.lifecycle_candidates_not_chart_qualified + v.exact_split_decisions <= v.unique_actionable
    && v.scenarios.every(s => s.actionable === v.unique_actionable)),
});
const token = z.string().regex(/^[0-9a-f]{64}$/);
const pageSchema = z.strictObject({
  ...envelope, study_id: aliasSchema, decisions: z.array(decisionSchema).max(100), total: count,
  offset: count.max(100000), limit: count.min(1).max(100), has_more: z.boolean(),
  next_offset: count.nullable(), continuation: token.nullable(),
}).refine(v => v.offset <= v.total && v.decisions.length === Math.min(v.limit, v.total - v.offset)
  && v.has_more === (v.offset + v.limit < v.total)
  && (v.has_more ? v.next_offset === v.offset + v.limit && v.continuation !== null
    : v.next_offset === null && v.continuation === null));
const detailSchema = z.strictObject({
  ...envelope, study_id: aliasSchema, decision: decisionSchema, detailed_lifecycle: notPersisted,
  economics: z.strictObject({ status: z.literal('WITHHELD'), reason_code: z.literal('NOT_APPROVED') }),
  chart: z.strictObject({ status: z.literal('UNAVAILABLE'), reason_code: z.literal('UNSUPPORTED') }),
});
export type Decision = z.infer<typeof decisionSchema>;
export type Inventory = z.infer<typeof inventorySchema>;
export type Page = z.infer<typeof pageSchema>;
export type Detail = z.infer<typeof detailSchema>;
export type Catalog = z.infer<typeof catalogSchema>;
export type Path = z.infer<typeof path>;
export type Profile = z.infer<typeof profile>;
export type Category = z.infer<typeof category>;

type Target =
  | { kind: 'capability'; target: string }
  | { kind: 'chart'; target: string; alias: string; id: string }
  | { kind: 'ready' | 'status' | 'catalog'; target: string }
  | { kind: 'inventory'; target: string; alias: string }
  | { kind: 'page'; target: string; alias: string; query: URLSearchParams }
  | { kind: 'detail'; target: string; alias: string; id: string };

function validDay(value: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || value.startsWith('0000')) return false;
  const ms = Date.parse(value + 'T00:00:00Z');
  return Number.isFinite(ms) && new Date(ms).toISOString().slice(0, 10) === value;
}
function boundedInt(value: string, min: number, max: number) {
  return /^(0|[1-9]\d{0,8})$/.test(value) && Number(value) >= min && Number(value) <= max;
}
function validQuery(query: URLSearchParams) {
  const allowed = ['search', 'from', 'to', 'path', 'profile', 'category', 'sort', 'limit', 'offset', 'continuation'];
  const keys = [...query.keys()];
  if (new Set(keys).size !== keys.length || keys.some(k => !allowed.includes(k))) return false;
  const from = query.get('from'), to = query.get('to');
  const sort = query.get('sort'), search = query.get('search');
  const offset = query.get('offset'), limit = query.get('limit'), continuation = query.get('continuation');
  if ((from !== null && !validDay(from)) || (to !== null && !validDay(to)) || (from && to && from > to)) return false;
  if (sort !== null && sort !== 'newest' && sort !== 'oldest') return false;
  if (search !== null && !/^[0-9T:+-]{0,25}$/.test(search)) return false;
  if (limit !== null && !boundedInt(limit, 1, 100)) return false;
  if (offset !== null && !boundedInt(offset, 0, 100000)) return false;
  if (continuation !== null && !token.safeParse(continuation).success) return false;
  if (Number(offset) > 0 && continuation === null) return false;
  if (query.has('path') || query.has('profile') || query.has('category')) {
    return path.safeParse(query.get('path')).success && profile.safeParse(query.get('profile')).success
      && category.safeParse(query.get('category')).success;
  }
  return true;
}

// Closed operation allowlist: no arbitrary URL, encoded path, host or proxy target.
export function parseTarget(target: string): Target | null {
  if (target === '/v2/chart/status') return { kind: 'capability', target };
  const chart = /^\/v2\/studies\/([a-z][a-z0-9-]{0,63})\/decisions\/([^/]+)\/chart$/.exec(target);
  if (chart?.[1] && chart[2] && canonicalDecision(chart[2])) {
    return { kind: 'chart', target, alias: chart[1], id: chart[2] };
  }
  if (target.length > 2048 || target.includes('#') || !target.startsWith('/v1/')) return null;
  const question = target.indexOf('?');
  const pathname = question < 0 ? target : target.slice(0, question);
  if (pathname.includes('%')) return null;
  if (question < 0) {
    if (pathname === '/v1/ready') return { kind: 'ready', target };
    if (pathname === '/v1/status') return { kind: 'status', target };
    if (pathname === '/v1/studies') return { kind: 'catalog', target };
  }
  const match = /^\/v1\/studies\/([a-z][a-z0-9-]{0,63})\/(inventory|decisions)(?:\/([^/]+))?$/.exec(pathname);
  if (!match) return null;
  const [, alias, operation, id] = match;
  if (alias === undefined) return null;
  if (operation === 'inventory') return question < 0 && id === undefined ? { kind: 'inventory', alias, target } : null;
  if (id !== undefined) return question < 0 && canonicalDecision(id) ? { kind: 'detail', alias, id, target } : null;
  const query = new URLSearchParams(question < 0 ? '' : target.slice(question + 1));
  return validQuery(query) ? { kind: 'page', alias, query, target } : null;
}

function pageMatches(value: Page, target: Extract<Target, {kind: 'page'}>) {
  const q = target.query;
  const ids = value.decisions.map(d => d.decision_id);
  const oldest = q.get('sort') === 'oldest';
  const from = q.get('from') ?? '', to = q.get('to') ?? '9999-12-31', search = q.get('search') ?? '';
  const filter = q.get('category');
  return value.study_id === target.alias && value.offset === Number(q.get('offset') ?? '0')
    && value.limit === Number(q.get('limit') ?? '50')
    && ids.every((id, i) => {
      const previous = ids[i - 1];
      return id.includes(search) && id.slice(0, 10) >= from && id.slice(0, 10) <= to
        && (previous === undefined || (oldest ? id > previous : id < previous));
    })
    && (filter === null || value.decisions.every(d => d.scenarios.some(s =>
      s.path === q.get('path') && s.profile === q.get('profile') && s.category === filter)));
}

// Return only validated, closed-schema objects. The server uses this before any
// response reaches the browser; the client repeats the check at its boundary.
export function decode(target: Target, raw: unknown, mode: Mode = 'FICTIONAL', alias?: string) {
  if (target.kind !== 'ready' && (!raw || typeof raw !== 'object' || !('data_mode' in raw) || raw.data_mode !== mode)) return null;
  if (alias && 'alias' in target && target.alias !== alias) return null;
  switch (target.kind) {
    case 'capability': {
      const r = capability.safeParse(raw);
      return r.success && (!alias || r.data.study_id === alias) ? { kind: 'capability' as const, value: r.data } : null;
    }
    case 'chart': {
      const r = chartPacket.safeParse(raw);
      return r.success && r.data.study_id === target.alias && r.data.decision_id === target.id
        && (target.id !== end || (r.data.chart.status === 'UNAVAILABLE' && r.data.chart.reason_code === 'UNSUPPORTED'))
        ? { kind: 'chart' as const, value: r.data } : null;
    }
    case 'ready': {
      const r = readySchema.safeParse(raw); return r.success ? { kind: 'ready' as const, value: r.data } : null;
    }
    case 'status': {
      const r = statusSchema.safeParse(raw); return r.success ? { kind: 'status' as const, value: r.data } : null;
    }
    case 'catalog': {
      const r = catalogSchema.safeParse(raw);
      if (!r.success) return null;
      const study = r.data.studies[0];
      return (!alias || study.study_id === alias) && (study.strategy_id !== null) === (mode === 'AUTHENTIC')
        && (study.strategy_version !== null) === (mode === 'AUTHENTIC') ? { kind: 'catalog' as const, value: r.data } : null;
    }
    case 'inventory': {
      const r = inventorySchema.safeParse(raw);
      return r.success && r.data.study_id === target.alias ? { kind: 'inventory' as const, value: r.data } : null;
    }
    case 'page': {
      const r = pageSchema.safeParse(raw);
      return r.success && pageMatches(r.data, target) ? { kind: 'page' as const, value: r.data } : null;
    }
    case 'detail': {
      const r = detailSchema.safeParse(raw);
      return r.success && r.data.study_id === target.alias && r.data.decision.decision_id === target.id
        ? { kind: 'detail' as const, value: r.data } : null;
    }
  }
}

export function sameDecision(a: Decision, b: Decision) {
  return a.decision_id === b.decision_id && a.scenarios.every(s => b.scenarios.some(t =>
    s.path === t.path && s.profile === t.profile && s.category === t.category && s.membership === t.membership));
}
export function laneLabel(lane: { path: Path; profile: Profile }) {
  return (lane.profile === 'REFERENCE_RAW' ? 'Reference ' : 'Adverse ')
    + (lane.path === 'BTC_OHLC_PATH_V1' ? 'OHLC' : 'OLHC');
}
