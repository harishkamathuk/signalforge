// Wrangler serves these files before the SSR handler. Keep its asset policy
// consistent with the private shell even when the worker runs in fixture mode.
const headers = {
  'cache-control': 'no-store, private',
  'referrer-policy': 'no-referrer',
  'content-security-policy': "default-src 'self'; connect-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; worker-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
};
export default {
  routeRules: {
    '/assets/**': { headers },
    '/favicon.ico': { headers },
    '/robots.txt': { headers },
  },
};
