import { describe, expect, it, vi, afterEach } from 'vitest';
import { configuration, connectedResearch } from '@/research/connected.server';
import { allowedSession } from '@/research/privacy.server';

const origin = 'https://example.example-tailnet.ts.net';
const host = new URL(origin).host;
const loopback = 'http://127.0.0.1:4173';
const token = 'a'.repeat(64);
const config = {
  SF335_CONNECTED_MODE: 'authentic', SF335_CONNECTED_STUDY_ALIAS: 'example-study',
  SF335_CONNECTED_API_ORIGIN: 'http://127.0.0.1:9001',
  SF335_CONNECTED_API_TOKEN: token, SF335_CONNECTED_BROWSER_ORIGIN: origin,
};
const shell = '/?mode=connected-authentic';
const api = '/api/research/v2/chart/status';

function request(path: string, address = origin, headers: Record<string, string> = {}, method = 'GET') {
  return new Request(address + path, {
    method, headers: { Host: host, 'x-sf335-connected': 'authentic', ...headers },
  });
}

afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

describe('SF369 private browser origin', () => {
  it('accepts an explicit exact HTTPS origin only for authentic mode; preserves loopback defaults', () => {
    expect(configuration(config).success).toBe(true);
    expect(configuration({ ...config, SF335_CONNECTED_BROWSER_ORIGIN: undefined }).data?.SF335_CONNECTED_BROWSER_ORIGIN).toBe(loopback);
    expect(configuration({ ...config, SF335_CONNECTED_MODE: 'fictional' }).success).toBe(false);
    expect(configuration({ ...config, SF335_CONNECTED_MODE: 'fictional', SF335_CONNECTED_BROWSER_ORIGIN: undefined }).success).toBe(true);
    for (const value of ['', 'http://' + host, origin + '/', origin + '?x=1', origin + '#x',
      'https://user@' + host, origin + ':443', 'https://EXAMPLE.example-tailnet.ts.net', 'null']) {
      expect(configuration({ ...config, SF335_CONNECTED_BROWSER_ORIGIN: value }).success).toBe(false);
    }
    expect(configuration({ ...config, SF335_CONNECTED_API_ORIGIN: origin }).success).toBe(false);
    expect(configuration({ ...config, SF335_CONNECTED_API_ORIGIN: loopback }).success).toBe(false);
    for (const [key, value] of Object.entries(config)) vi.stubEnv(key, value);
    expect(configuration({}).data?.SF335_CONNECTED_BROWSER_ORIGIN).toBe(origin);
    expect(configuration({ SF335_CONNECTED_BROWSER_ORIGIN: 'http://invalid.example' }).success).toBe(false);
  });

  it('accepts exact HTTPS and the fixed-host HTTP transport behind a TLS gateway', async () => {
    const capability = { schema: 'sf-research-chart-v1', data_mode: 'AUTHENTIC',
      execution_valid: false, certainty: 'SCENARIO_CONDITIONED', window: 'IS',
      study_id: 'example-study', ready: true, chart_supported: true, cache_ttl_ms: 0 };
    const fetchMock = vi.fn(() => Promise.resolve(new Response(JSON.stringify(capability), {
      headers: { 'content-type': 'application/json', 'cache-control': 'no-store, private' },
    })));
    vi.stubGlobal('fetch', fetchMock);
    for (const [address, headers] of [
      [origin, { Origin: origin }],
      ['http://' + host, { Origin: origin, 'x-forwarded-proto': 'https', 'x-forwarded-host': host }],
    ] as const) {
      expect(allowedSession(request(shell, address, headers), 'example-study', origin)).toBe(true);
      const response = await connectedResearch(request(api, address, headers), config);
      expect(response.status).toBe(200);
      expect(await response.json()).toEqual(capability);
      expect(response.headers.get('cache-control')).toBe('no-store, private');
    }
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock).toHaveBeenCalledWith('http://127.0.0.1:9001/v2/chart/status', expect.objectContaining({
      headers: { Authorization: 'Bearer ' + token }, redirect: 'manual', cache: 'no-store',
    }));
  });

  it('denies conflicting host, origin, scheme and forwarded metadata at both boundaries before any fetch', async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    const cases: Array<[string, Record<string, string>]> = [
      [origin, { Host: 'other.example' }], [origin, { Origin: 'https://other.example' }],
      [origin, { Origin: 'null' }], [origin, { Origin: 'http://' + host }],
      ['https://other.example', { 'x-forwarded-host': host, 'x-forwarded-proto': 'https' }],
      [loopback, { 'x-forwarded-host': host, 'x-forwarded-proto': 'https' }],
      ['http://' + host, {}], ['http://' + host, { 'x-forwarded-proto': 'http' }],
      [origin, { 'x-forwarded-host': 'other.example' }], [origin, { 'x-forwarded-proto': 'http' }],
      [origin, { 'x-forwarded-proto': 'https, https' }], [origin, { 'x-forwarded-host': host + ', ' + host }],
      [origin, { forwarded: 'host=' + host + ';proto=https' }],
      [origin, { 'x-forwarded-port': '80' }], [origin, { authorization: 'Bearer ' + token }],
      [origin, { 'content-length': '1' }], [origin, { 'transfer-encoding': 'chunked' }],
    ];
    for (const [address, headers] of cases) {
      expect(allowedSession(request(shell, address, headers), 'example-study', origin)).toBe(false);
      const response = await connectedResearch(request(api, address, headers), config);
      expect(response.status).toBe(403);
      expect(await response.text()).not.toContain(token);
    }
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('retains root/mode/alias/route/header/method restrictions', async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    for (const path of ['/', '/overview?mode=connected-authentic', shell + '&mode=connected-authentic',
      shell + '&study=other', shell + '&decision=2026-01-01T00:05:00%2B00:00', shell + '&extra=1']) {
      expect(allowedSession(request(path), 'example-study', origin)).toBe(false);
    }
    expect(allowedSession(request(shell, origin, {}, 'POST'), 'example-study', origin)).toBe(false);
    expect((await connectedResearch(request(api, origin, {}, 'POST'), config)).status).toBe(405);
    expect((await connectedResearch(request(api, origin, { 'x-sf335-connected': '1' }), config)).status).toBe(403);
    expect((await connectedResearch(request(api, origin, { 'x-sf335-connected': '' }), config)).status).toBe(403);
    expect((await connectedResearch(request(api, origin, { 'sec-fetch-site': 'cross-site' }), config)).status).toBe(403);
    expect((await connectedResearch(request('/api/research/v1/studies/other/inventory'), config)).status).toBe(403);
    expect((await connectedResearch(request(api + '?unknown=1'), config)).status).toBe(400);
    expect((await connectedResearch(request(api), { ...config, SF335_CONNECTED_BROWSER_ORIGIN: '' })).status).toBe(503);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
