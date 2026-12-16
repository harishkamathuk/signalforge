import { z } from 'zod';
import { decode, parseTarget } from './connected-contract';

const browserOrigin = 'http://127.0.0.1:4173';
const prefix = '/api/research';
const maxBytes = 256 * 1024;
const headers = {
  'Content-Type': 'application/json', 'Cache-Control': 'no-store, private',
  'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY',
};
const configSchema = z.object({
  SF335_CONNECTED_MODE: z.literal('fictional'),
  SF335_CONNECTED_API_ORIGIN: z.string().regex(/^http:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/)
    .refine(value => Number(value.split(':').at(-1)) <= 65535 && value !== browserOrigin),
  SF335_CONNECTED_API_TOKEN: z.string().regex(/^[0-9a-f]{64}$/),
});
const upstreamError = z.strictObject({
  schema: z.literal('sf-research-api-v1'),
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

// No arbitrary upstream requests or incoming headers are forwarded. Configuration
// is read solely by the production server. The response must be fictional even
// if an operator mistakenly points the mediator at an authentic service.
export async function connectedResearch(request: Request, env: unknown): Promise<Response> {
  try {
    const url = new URL(request.url);
    if (request.method !== 'GET') return deny('TRANSPORT_DENIED', 405);
    if (url.origin !== browserOrigin || request.headers.get('host') !== '127.0.0.1:4173'
        || ![null, browserOrigin].includes(request.headers.get('origin'))
        || ![null, 'same-origin'].includes(request.headers.get('sec-fetch-site'))
        || request.headers.get('x-sf335-connected') !== '1'
        || request.headers.has('authorization') || request.body !== null
        || ![null, '0'].includes(request.headers.get('content-length'))
        || request.headers.has('transfer-encoding') || !url.pathname.startsWith(prefix + '/')) {
      return deny('TRANSPORT_DENIED', 403);
    }
    const target = parseTarget(url.pathname.slice(prefix.length) + url.search);
    if (!target) return deny('INVALID_QUERY', 400);
    const binding = configSchema.safeParse(env);
    const explicit = typeof env === 'object' && env !== null && (
      'SF335_CONNECTED_MODE' in env || 'SF335_CONNECTED_API_ORIGIN' in env || 'SF335_CONNECTED_API_TOKEN' in env
    );
    const config = binding.success || explicit ? binding : configSchema.safeParse(
      typeof process === 'undefined' ? undefined : {
        SF335_CONNECTED_MODE: process.env['SF335_CONNECTED_MODE'],
        SF335_CONNECTED_API_ORIGIN: process.env['SF335_CONNECTED_API_ORIGIN'],
        SF335_CONNECTED_API_TOKEN: process.env['SF335_CONNECTED_API_TOKEN'],
      },
    );
    if (!config.success) return deny('NOT_CONFIGURED', 503);
    let response: Response;
    try {
      response = await fetch(config.data.SF335_CONNECTED_API_ORIGIN + target.target, {
        method: 'GET', headers: { Authorization: 'Bearer ' + config.data.SF335_CONNECTED_API_TOKEN },
        cache: 'no-store', redirect: 'manual', signal: AbortSignal.timeout(20000),
      });
    } catch (error) {
      console.warn('SF335_UPSTREAM_FAILURE', upstreamFailure(error));
      return deny('DISCONNECTED', 503);
    }
    if (response.status === 404 || response.status === 405) {
      await response.body?.cancel();
      return deny('TRANSPORT_DENIED', 403);
    }
    if (![200, 400, 503].includes(response.status)
        || !response.headers.get('content-type')?.startsWith('application/json')
        || response.headers.get('cache-control') !== 'no-store, private' || !response.body) {
      await response.body?.cancel();
      return deny('INVALID_RESPONSE', 503);
    }
    const reader = response.body.getReader();
    const chunks: Uint8Array[] = [];
    let size = 0;
    try {
      for (;;) {
        const part = await reader.read();
        if (part.done) break;
        size += part.value.byteLength;
        if (size > maxBytes) {
          await reader.cancel();
          return deny('INVALID_RESPONSE', 503);
        }
        chunks.push(part.value);
      }
    } finally {
      reader.releaseLock();
    }
    const body = new Uint8Array(size);
    let offset = 0;
    for (const part of chunks) { body.set(part, offset); offset += part.byteLength; }
    let raw: unknown;
    try {
      raw = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(body));
    } catch {
      return deny('INVALID_RESPONSE', 503);
    }
    if (response.status !== 200) {
      const error = upstreamError.safeParse(raw);
      if (error.success && response.status === 400 && error.data.code === 'INVALID_QUERY') return deny('INVALID_QUERY', 400);
      if (error.success && response.status === 503 && error.data.code === 'EVIDENCE_UNAVAILABLE') return deny('EVIDENCE_UNAVAILABLE', 503);
      return deny('INVALID_RESPONSE', 503);
    }
    const decoded = decode(target, raw);
    if (!decoded) return deny('INVALID_RESPONSE', 503);
    return new Response(JSON.stringify(decoded.value), { status: 200, headers });
  } catch {
    // Do not log upstream payloads, paths, credentials or exception strings.
    return deny('DISCONNECTED', 503);
  }
}
