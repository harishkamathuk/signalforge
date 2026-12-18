import { readWire } from './wire';
import { z } from 'zod';
import { aliasSchema, decode, parseTarget } from './connected-contract';

import { allowedBrowserOrigin, loopbackBrowserOrigin, validBrowserOrigin } from './browser-origin.server';
const prefix = '/api/research';

const headers = {
  'Content-Type': 'application/json', 'Cache-Control': 'no-store, private',
  'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY',
};
const configSchema = z.object({
  SF335_CONNECTED_MODE: z.enum(['fictional', 'authentic']),
  SF335_CONNECTED_STUDY_ALIAS: aliasSchema.optional(),
  SF335_LOCAL_TIMING_EXCEPTION: z.literal('owner-private-v1').optional(),
  SF335_CONNECTED_BROWSER_ORIGIN: z.string().refine(validBrowserOrigin).default(loopbackBrowserOrigin),
  SF335_CONNECTED_API_ORIGIN: z.string().regex(/^http:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/)
    .refine(value => Number(value.split(':').at(-1)) <= 65535 && value !== loopbackBrowserOrigin),
  SF335_CONNECTED_API_TOKEN: z.string().regex(/^[0-9a-f]{64}$/),
}).refine(value => value.SF335_CONNECTED_MODE === 'authentic'
  || (value.SF335_CONNECTED_BROWSER_ORIGIN === loopbackBrowserOrigin && value.SF335_LOCAL_TIMING_EXCEPTION === undefined));
const upstreamError = z.strictObject({
  schema: z.enum(['sf-research-api-v1', 'sf-research-chart-v1']),
  code: z.enum(['INVALID_QUERY', 'EVIDENCE_UNAVAILABLE']),
});
// Worker runtimes support manual redirects consistently; never let a bearer
// follow a redirect to any other origin. Keep any failure diagnostics bounded.
function upstreamFailure(error: unknown) {
  const message = error instanceof Error ? error.message : '';
  if (/redirect/i.test(message)) return 'REDIRECT_POLICY';
  if (/cache/i.test(message)) return 'CACHE_POLICY';
  if (/abort|timeout/i.test(message)) return 'TIMEOUT';
  if (/refused|disallowed|private|network|connect|fetch/i.test(message)) return 'NETWORK';
  return 'OTHER';
}
type ErrorCode = 'INVALID_QUERY' | 'EVIDENCE_UNAVAILABLE' | 'TRANSPORT_DENIED' | 'DISCONNECTED' | 'INVALID_RESPONSE' | 'NOT_CONFIGURED';
function deny(code: ErrorCode, status: number) {
  return new Response(JSON.stringify({ schema: 'sf335-connected-error-v1', code }), { status, headers });
}

export function configuration(env: unknown) {
  const binding = configSchema.safeParse(env);
  const explicit = typeof env === 'object' && env !== null && (
    'SF335_LOCAL_TIMING_EXCEPTION' in env || 'SF335_CONNECTED_BROWSER_ORIGIN' in env || 'SF335_CONNECTED_STUDY_ALIAS' in env || 'SF335_CONNECTED_MODE' in env || 'SF335_CONNECTED_API_ORIGIN' in env || 'SF335_CONNECTED_API_TOKEN' in env
  );
  return binding.success || explicit ? binding : configSchema.safeParse(
    typeof process === 'undefined' ? undefined : {
      SF335_CONNECTED_BROWSER_ORIGIN: process.env['SF335_CONNECTED_BROWSER_ORIGIN'],
      SF335_LOCAL_TIMING_EXCEPTION: process.env['SF335_LOCAL_TIMING_EXCEPTION'],
      SF335_CONNECTED_STUDY_ALIAS: process.env['SF335_CONNECTED_STUDY_ALIAS'],
      SF335_CONNECTED_MODE: process.env['SF335_CONNECTED_MODE'],
      SF335_CONNECTED_API_ORIGIN: process.env['SF335_CONNECTED_API_ORIGIN'],
      SF335_CONNECTED_API_TOKEN: process.env['SF335_CONNECTED_API_TOKEN'],
    },
  );
}

// Keep the upstream mode and credentials under server control.
export async function connectedResearch(request: Request, env: unknown): Promise<Response> {
  try {
    const url = new URL(request.url);
    if (request.method !== 'GET') return deny('TRANSPORT_DENIED', 405);
    const config = configuration(env);
    if (!config.success) return deny('NOT_CONFIGURED', 503);
    if (!allowedBrowserOrigin(request, config.data.SF335_CONNECTED_BROWSER_ORIGIN)
        || ![null, 'same-origin'].includes(request.headers.get('sec-fetch-site'))
        || !['1', 'authentic'].includes(request.headers.get('x-sf335-connected') ?? '')
        || request.headers.has('authorization') || request.body !== null
        || ![null, '0'].includes(request.headers.get('content-length'))
        || request.headers.has('transfer-encoding') || !url.pathname.startsWith(prefix + '/')) {
      return deny('TRANSPORT_DENIED', 403);
    }
    if (request.url.endsWith('?') || url.hash) return deny('INVALID_QUERY', 400);
    const target = parseTarget(url.pathname.slice(prefix.length) + url.search);
    if (!target) return deny('INVALID_QUERY', 400);
    const authentic = config.data.SF335_CONNECTED_MODE === 'authentic';
    const alias = config.data.SF335_CONNECTED_STUDY_ALIAS;
    if (authentic && !alias) return deny('NOT_CONFIGURED', 503);
    if (request.headers.get('x-sf335-connected') !== (authentic ? 'authentic' : '1')
        || (alias && 'alias' in target && alias !== target.alias)) return deny('TRANSPORT_DENIED', 403);
    let response: Response;
    try {
      response = await fetch(config.data.SF335_CONNECTED_API_ORIGIN + target.target, {
        method: 'GET', headers: { Authorization: 'Bearer ' + config.data.SF335_CONNECTED_API_TOKEN },
        cache: 'no-store', redirect: 'manual', signal: AbortSignal.timeout(config.data.SF335_LOCAL_TIMING_EXCEPTION === 'owner-private-v1' ? 120000 : 20000),
      });
    } catch (error) {
      console.warn('SF335_UPSTREAM_FAILURE', upstreamFailure(error));
      return deny('DISCONNECTED', 503);
    }
    if (response.status === 404 || response.status === 405) {
      await response.body?.cancel();
      return deny('TRANSPORT_DENIED', 403);
    }
    let raw: unknown;
    try { raw = await readWire(response); } catch { return deny('INVALID_RESPONSE', 503); }
    if (response.status !== 200) {
      const error = upstreamError.safeParse(raw);
      if (!error.success || error.data.schema !== (target.target.startsWith('/v2/') ? 'sf-research-chart-v1' : 'sf-research-api-v1')) return deny('INVALID_RESPONSE', 503);
      if (response.status === 400 && error.data.code === 'INVALID_QUERY') return deny('INVALID_QUERY', 400);
      if (response.status === 503 && error.data.code === 'EVIDENCE_UNAVAILABLE') return deny('EVIDENCE_UNAVAILABLE', 503);
      return deny('INVALID_RESPONSE', 503);
    }
    const decoded = decode(target, raw, authentic ? 'AUTHENTIC' : 'FICTIONAL', alias);
    if (!decoded) return deny('INVALID_RESPONSE', 503);
    return new Response(JSON.stringify(decoded.value), { status: 200, headers });
  } catch {
    // Do not log upstream payloads, paths, credentials or exception strings.
    return deny('DISCONNECTED', 503);
  }
}
