import { aliasSchema, canonicalDecision } from './connected-contract';

export function allowedSession(request: Request, alias: string) {
  const url = new URL(request.url);
  const q = url.searchParams;
  const keys = [...q.keys()];
  const decision = q.get('decision');
  return url.origin === 'http://127.0.0.1:4173' && request.headers.get('host') === url.host
    && [null, url.origin].includes(request.headers.get('origin'))
    && request.method === 'GET' && url.pathname === '/' && q.get('mode') === 'connected-authentic'
    && keys.length === new Set(keys).size && keys.every(k => ['mode', 'study', 'decision'].includes(k))
    && aliasSchema.safeParse(alias).success && (!q.has('study') || q.get('study') === alias)
    && (decision === null || (q.has('study') && canonicalDecision(decision)));
}

export async function privateResponse(response: Response) {
  const headers = new Headers(response.headers);
  let body: BodyInit | null = response.body;
  let script = "'self'";
  if (headers.get('content-type')?.startsWith('text/html')) {
    // Only the server-rendered, fixed connected shell needs inline hydration.
    const nonce = crypto.randomUUID().replaceAll('-', '');
    script += " 'nonce-" + nonce + "'";
    body = (await response.text()).replaceAll(/<script(?=[\s>])/g, '<script nonce="' + nonce + '"');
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
