import { agrees, type Chart, type Mode } from './chart-contract';
import { readWire } from './wire';
import { z } from 'zod';
import { aliasSchema, canonicalDecision, decode, parseTarget, sameDecision, type Catalog, type Detail, type Inventory, type Page } from './connected-contract';

const errorSchema = z.strictObject({
  schema: z.literal('sf335-connected-error-v1'),
  code: z.enum(['INVALID_QUERY', 'EVIDENCE_UNAVAILABLE', 'TRANSPORT_DENIED', 'DISCONNECTED', 'INVALID_RESPONSE', 'NOT_CONFIGURED']),
});
export type FailureCode = z.infer<typeof errorSchema>['code'] | 'INVALID_SELECTION' | 'STALE_CONTINUATION';

export class ConnectedFailure extends Error {
  constructor(readonly code: FailureCode, readonly transportReady = false) {
    super(code);
  }
}
export interface Cursor {
  offset: number;
  continuation: string;
}
export interface ConnectedRequest {
  mode?: Mode;
  study: string | null;
  decision: string | null;
  query: string;
  cursor: Cursor | null;
}
export interface ConnectedSnapshot {
  study: Catalog['studies'][0];
  inventory: Inventory['inventory'];
  page: Page;
  chart: Chart | null;
  populationReview?: Mode;
  detail: Detail | null;
}
async function readTarget(targetString: string, signal: AbortSignal, mode: Mode) {
  const target = parseTarget(targetString);
  if (!target) throw new ConnectedFailure('INVALID_QUERY');
  let response: Response;
  try {
    response = await fetch('/api/research' + target.target, {
      headers: { 'x-sf335-connected': mode === 'AUTHENTIC' ? 'authentic' : '1' }, cache: 'no-store', redirect: 'error', signal,
    });
  } catch {
    throw new ConnectedFailure('DISCONNECTED');
  }
  let raw: unknown;
  try { raw = await readWire(response); } catch { throw new ConnectedFailure('INVALID_RESPONSE'); }
  if (!response.ok) {
    const error = errorSchema.safeParse(raw);
    if (!error.success) throw new ConnectedFailure('INVALID_RESPONSE');
    const code = error.data.code;
    const valid = code === 'TRANSPORT_DENIED' ? [403, 405].includes(response.status)
      : response.status === (code === 'INVALID_QUERY' ? 400 : 503);
    throw new ConnectedFailure(valid ? code : 'INVALID_RESPONSE');
  }
  const decoded = decode(target, raw, mode);
  if (!decoded) throw new ConnectedFailure('INVALID_RESPONSE');
  return decoded;
}

// No shared fixture cache. Every connected request revalidates through the
// production mediator. A list and its selected detail must agree if both carry
// that decision; no inference from a list row or a different identity.
export async function loadConnected(request: ConnectedRequest, signal: AbortSignal): Promise<ConnectedSnapshot> {
  // A selected decision is a composite identity, never a timestamp to resolve
  // against whichever study happens to be discovered in this process.
  if ((request.study !== null && !aliasSchema.safeParse(request.study).success)
      || (request.decision !== null && (request.study === null || !canonicalDecision(request.decision)))) {
    throw new ConnectedFailure('INVALID_SELECTION');
  }
  const read = (target: string, abort: AbortSignal) => readTarget(target, abort, request.mode ?? 'FICTIONAL');
  const ready = await read('/v1/ready', signal);
  if (ready.kind !== 'ready') throw new ConnectedFailure('INVALID_RESPONSE');
  try {
    const status = await read('/v1/status', signal);
    const catalog = await read('/v1/studies', signal);
    if (status.kind !== 'status' || catalog.kind !== 'catalog') throw new ConnectedFailure('INVALID_RESPONSE');
    const study = catalog.value.studies[0];
    if (request.study !== null && request.study !== study.study_id) throw new ConnectedFailure('INVALID_SELECTION');
    const support = await read('/v2/chart/status', signal);
    if (support.kind !== 'capability' || support.value.study_id !== study.study_id) throw new ConnectedFailure('INVALID_RESPONSE');
    const prefix = '/v1/studies/' + study.study_id;
    const inventory = await read(prefix + '/inventory', signal);
    const query = new URLSearchParams(request.query);
    if (request.cursor !== null) {
      query.set('offset', String(request.cursor.offset));
      query.set('continuation', request.cursor.continuation);
    }
    let page;
    try {
      page = await read(prefix + '/decisions?' + query.toString(), signal);
    } catch (error) {
      if (request.cursor !== null && error instanceof ConnectedFailure && error.code === 'INVALID_QUERY') {
        throw new ConnectedFailure('STALE_CONTINUATION');
      }
      throw error;
    }
    if (inventory.kind !== 'inventory' || page.kind !== 'page'
        || inventory.value.inventory.unique_actionable !== study.unique_actionable
        || page.value.total > study.unique_actionable) throw new ConnectedFailure('INVALID_RESPONSE');
    let chart: Chart | null = null;
    let detail: Detail | null = null;
    let populationReview: Mode | undefined;
    if (request.decision !== null) {
      // Literal canonical timestamp in the path; URLSearchParams is only for query fields.
      const selected = await read(prefix + '/decisions/' + request.decision, signal);
      if (selected.kind !== 'detail') throw new ConnectedFailure('INVALID_RESPONSE');
      const listed = page.value.decisions.find(d => d.decision_id === request.decision);
      if (listed && !sameDecision(listed, selected.value.decision)) throw new ConnectedFailure('INVALID_RESPONSE');
      detail = selected.value;
      const result = await read('/v2/studies/' + study.study_id + '/decisions/' + request.decision + '/chart', signal);
      if (result.kind !== 'chart' || !agrees(result.value.chart, detail.decision, result.value.schema === 'sf-research-chart-population-v1')) throw new ConnectedFailure('INVALID_RESPONSE');
      chart = result.value.chart;
      if (result.value.schema === 'sf-research-chart-population-v1') {
        populationReview = result.value.data_mode;
      }
    }
    return { study, inventory: inventory.value.inventory, page: page.value, detail, chart,
      ...(populationReview ? { populationReview } : {}) };
  } catch (error) {
    const code = error instanceof ConnectedFailure ? error.code : 'DISCONNECTED';
    throw new ConnectedFailure(code, true);
  }
}
