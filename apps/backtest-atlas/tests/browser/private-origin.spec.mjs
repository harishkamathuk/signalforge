import { test, expect } from '@playwright/test';
import { createServer, request } from 'node:http';

const host = 'example.example-tailnet.ts.net';
const origin = 'https://' + host;
const token = 'a'.repeat(64);
const shell = '/?mode=connected-authentic';
const api = '/api/research/v2/chart/status';
const capability = { schema: 'sf-research-chart-v1', data_mode: 'AUTHENTIC',
  execution_valid: false, certainty: 'SCENARIO_CONDITIONED', window: 'IS',
  study_id: 'example-study', ready: true, chart_supported: true, cache_ttl_ms: 0 };

function gateway(path, overrides = {}) {
  return new Promise((resolve, reject) => {
    const req = request({ hostname: '127.0.0.1', port: 4173, path, method: 'GET',
      headers: { Host: host, 'X-Forwarded-Proto': 'https', 'X-Forwarded-Host': host,
        'X-SF335-Connected': 'authentic', ...overrides } }, response => {
      response.setEncoding('utf8');
      let body = '';
      response.on('data', chunk => { body += chunk; });
      response.on('end', () => resolve({ status: response.statusCode, headers: response.headers, body }));
      response.on('error', reject);
    });
    req.on('error', reject);
    req.end();
  });
}

test('production worker accepts only the configured private gateway origin', async () => {
  const reads = [];
  const upstream = createServer((req, res) => {
    reads.push({ path: req.url, authorization: req.headers.authorization, origin: req.headers.origin });
    res.writeHead(200, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store, private' });
    res.end(JSON.stringify(capability));
  });
  await new Promise((resolve, reject) => {
    upstream.once('error', reject);
    upstream.listen(4191, '127.0.0.1', resolve);
  });
  try {
    const response = await gateway(shell + '&study=example-study');
    expect(response.status).toBe(200);
    expect(response.headers['content-security-policy']).toContain("connect-src 'self'");
    expect(response.headers['cache-control']).toBe('no-store, private');
    expect(response.headers['referrer-policy']).toBe('no-referrer');
    expect(response.body).not.toContain(token);
    // Control: AUTHENTIC with no server timing opt-in must not carry the LOCAL marker.
    expect(response.body).not.toContain('data-sf335-local-timing');
    expect((await gateway(shell + '&timing=owner-private-v1')).status).toBe(403);
    expect(response.body).not.toContain('example-study');
    // The application's ordinary same-origin GET sends no Origin header.
    // Pinned Wrangler rewrites same-host URL-valued headers to its internal
    // HTTP scheme; never admit that downgraded Origin at the app boundary.
    const good = await gateway(api, { 'Sec-Fetch-Site': 'same-origin' });
    expect(good.status, 'same-origin GET; upstream reads: ' + reads.length).toBe(200);
    expect(JSON.parse(good.body)).toEqual(capability);
    expect(good.headers['cache-control']).toBe('no-store, private');
    expect(good.headers['access-control-allow-origin']).toBeUndefined();
    // Even an explicitly supplied HTTPS Origin is rewritten by the pinned
    // runner. The synthetic unit test covers an unmodified HTTPS Origin.
    // Both rewritten and genuinely wrong-scheme values must fail closed.
    expect((await gateway(api, { Origin: origin })).status).toBe(403);
    expect((await gateway(api, { Origin: 'http://' + host })).status).toBe(403);
    for (const headers of [{ Host: '127.0.0.1:4173' }, { Host: 'wrong.example' },
      { Origin: 'https://wrong.example' }, { 'X-Forwarded-Host': 'wrong.example' },
      { 'X-Forwarded-Proto': 'http' }, { Forwarded: 'host=' + host + ';proto=https' },
      { Authorization: 'Bearer ' + token }]) {
      for (const path of [shell, api]) {
        const denied = await gateway(path, headers);
        expect(denied.status).toBe(403);
        expect(denied.body).not.toContain(token);
      }
    }
    expect((await gateway(api, { 'X-SF335-Connected': '1' })).status).toBe(403);
    expect(reads).toEqual([{ path: '/v2/chart/status', authorization: 'Bearer ' + token, origin: undefined }]);
  } finally {
    await new Promise((resolve, reject) => upstream.close(error => error ? reject(error) : resolve()));
  }
});
