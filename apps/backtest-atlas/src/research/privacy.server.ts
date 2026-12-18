import { aliasSchema, canonicalDecision } from './connected-contract';

import { allowedBrowserOrigin } from './browser-origin.server';

export function allowedSession(request: Request, alias: string, browserOrigin: string) {
  const url = new URL(request.url);
  const q = url.searchParams;
  const keys = [...q.keys()];
  const decision = q.get('decision');
  return allowedBrowserOrigin(request, browserOrigin)
    && !request.headers.has('authorization') && request.body === null
    && [null, '0'].includes(request.headers.get('content-length'))
    && !request.headers.has('transfer-encoding')
    && request.method === 'GET' && url.pathname === '/' && q.get('mode') === 'connected-authentic'
    && keys.length === new Set(keys).size && keys.every(k => ['mode', 'study', 'decision'].includes(k))
    && aliasSchema.safeParse(alias).success && (!q.has('study') || q.get('study') === alias)
    && (decision === null || (q.has('study') && canonicalDecision(decision)));
}

export async function privateResponse(response: Response, ownerLocalTiming = false) {
  const headers = new Headers(response.headers);
  let body: BodyInit | null = response.body;
  let script = "'self'";
  if (headers.get('content-type')?.startsWith('text/html')) {
    // Only the server-rendered, fixed connected shell needs inline hydration.
    const nonce = crypto.randomUUID().replaceAll('-', '');
    script += " 'nonce-" + nonce + "'";
    const html = await response.text();
    // Exact server-supplied marker contains no secret or research evidence.
    body = (ownerLocalTiming ? html.replace(/<html(?=[\s>])/i,
      '<html data-sf335-local-timing="owner-private-v1"') : html)
      .replaceAll(/<script(?=[\s>])/g, '<script nonce="' + nonce + '"');
    headers.delete('content-length');
  }
  headers.set('Content-Security-Policy', [
    "default-src 'self'", "connect-src 'self'", 'script-src ' + script,
    "style-src 'self' 'unsafe-inline'", "img-src 'self' data:", "font-src 'self'",
    "worker-src 'none'", "frame-src 'none'", "object-src 'none'", "base-uri 'none'", "frame-ancestors 'none'", "form-action 'none'",
  ].join('; '));
  headers.set('Cache-Control', 'no-store, private');
  headers.set('Referrer-Policy', 'no-referrer');
  headers.set('X-Content-Type-Options', 'nosniff');
  return new Response(body, { status: response.status, headers });
}
