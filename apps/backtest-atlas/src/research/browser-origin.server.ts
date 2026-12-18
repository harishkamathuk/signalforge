// This is the browser-facing origin, never the upstream API origin.
export const loopbackBrowserOrigin = 'http://127.0.0.1:4173';

export function validBrowserOrigin(value: string) {
  if (value === loopbackBrowserOrigin) return true;
  try {
    const url = new URL(value);
    // No paths, userinfo, query, fragments, implicit normalization or HTTP downgrade.
    return url.protocol === 'https:' && url.origin === value
      && !url.username && !url.password && url.pathname === '/';
  } catch {
    return false;
  }
}

export function allowedBrowserOrigin(request: Request, browserOrigin: string) {
  const expected = new URL(browserOrigin);
  const url = new URL(request.url);
  const headers = request.headers;
  const proto = expected.protocol.slice(0, -1);
  const forwardedProto = headers.get('x-forwarded-proto');
  // Serve terminates TLS on the owner-only gateway and forwards HTTP to
  // loopback. Some runtimes retain that HTTP scheme, others reconstruct HTTPS.
  // Only the configured host is admissible in either representation. Forwarded
  // metadata never chooses an origin or establishes caller identity.
  const proxyHttp = proto === 'https' && url.origin === 'http://' + expected.host
    && forwardedProto === 'https';
  return (url.origin === browserOrigin || proxyHttp)
    && !url.username && !url.password
    && headers.get('host') === expected.host
    && [null, browserOrigin].includes(headers.get('origin'))
    && !headers.has('forwarded')
    && [null, expected.host].includes(headers.get('x-forwarded-host'))
    && [null, proto].includes(forwardedProto)
    && [null, expected.port || (proto === 'https' ? '443' : '80')].includes(headers.get('x-forwarded-port'));
}
