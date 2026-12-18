import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { connectedResearch } from '@/research/connected.server';

const fixture: unknown = JSON.parse(readFileSync(resolve('../../tests/fixtures/sf366/decision-v1.json'), 'utf8'));
const target = '/api/research/v1/studies/fixture-study/decisions/2025-10-31T00:05:00+00:00';
const token = '1'.repeat(64);
const config = {
  SF335_CONNECTED_MODE: 'fictional', SF335_CONNECTED_API_ORIGIN: 'http://127.0.0.1:9001',
  SF335_CONNECTED_API_TOKEN: token,
};
const upstreamHeaders = { 'Content-Type': 'application/json', 'Cache-Control': 'no-store, private' };

function request(path = target, headers: Record<string, string> = {}) {
  return new Request('http://127.0.0.1:4173' + path, {
    headers: { Host: '127.0.0.1:4173', 'x-sf335-connected': '1', ...headers },
  });
}
function upstream(value: unknown, status = 200) {
  return new Response(JSON.stringify(value), { status, headers: upstreamHeaders });
}

afterEach(() => vi.unstubAllGlobals());

describe('connected server boundary', () => {
  it('forwards only exact allowlisted path and server bearer, never incoming headers', async () => {
    const fetchMock = vi.fn().mockResolvedValue(upstream(fixture));
    vi.stubGlobal('fetch', fetchMock);
    const response = await connectedResearch(request(target, { 'x-untrusted': 'do-not-forward' }), config);
    expect(response.status).toBe(200);
    expect(response.headers.get('cache-control')).toBe('no-store, private');
    expect(await response.json()).toEqual(fixture);
    expect(fetchMock).toHaveBeenCalledWith('http://127.0.0.1:9001' + target.slice('/api/research'.length), expect.objectContaining({
      headers: { Authorization: 'Bearer ' + token }, redirect: 'manual', cache: 'no-store',
    }));
  });
  it('denies cross-origin, wrong host, arbitrary endpoint and missing opt-in before fetch', async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    expect((await connectedResearch(request(target, { Origin: 'https://example.invalid' }), config)).status).toBe(403);
    expect((await connectedResearch(request(target, { Host: 'example.invalid' }), config)).status).toBe(403);
    expect((await connectedResearch(request('/api/research/v1/view'), config)).status).toBe(400);
    expect((await connectedResearch(request(), { ...config, SF335_CONNECTED_MODE: 'authentic' })).status).toBe(503);
    expect(fetchMock).not.toHaveBeenCalled();
  });
  it('never returns authentic or malformed evidence, even with a configured upstream', async () => {
    const invalid = { schema: 'sf-research-api-v1', data_mode: 'AUTHENTIC', private_value: token };
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(upstream(invalid)));
    const response = await connectedResearch(request(), config);
    expect(response.status).toBe(503);
    const body = await response.text();
    expect(body).toBe('{"schema":"sf335-connected-error-v1","code":"INVALID_RESPONSE"}');
    expect(body.includes(token)).toBe(false);
  });
  it('rejects redirect responses without forwarding their destination or repeating the bearer', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, {
      status: 302, headers: { Location: 'https://example.invalid/' + token },
    }));
    vi.stubGlobal('fetch', fetchMock);
    const result = await connectedResearch(request(), config);
    expect(result.status).toBe(503);
    expect(result.headers.has('location')).toBe(false);
    expect((await result.text()).includes(token)).toBe(false);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
  it('distinguishes denial from invalid query and disconnect without reflecting errors', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(upstream({ schema: 'sf-research-api-v1', code: 'EVIDENCE_UNAVAILABLE' }, 503)));
    expect(await (await connectedResearch(request(), config)).json()).toEqual({
      schema: 'sf335-connected-error-v1', code: 'EVIDENCE_UNAVAILABLE',
    });
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error(token)));
    const disconnected = await connectedResearch(request(), config);
    expect(await disconnected.json()).toEqual({ schema: 'sf335-connected-error-v1', code: 'DISCONNECTED' });
  });
});

describe('SF367 server-bound synthetic sessions', () => {
  const chart = JSON.parse(readFileSync(resolve('../../tests/fixtures/sf367/chart-v1.json'), 'utf8'));
  const path = '/api/research/v2/studies/example-study/decisions/2026-01-01T00:05:00+00:00/chart';
  const bindings = { ...config, SF335_CONNECTED_MODE: 'authentic', SF335_CONNECTED_STUDY_ALIAS: 'example-study' };
  const optIn = { 'x-sf335-connected': 'authentic' };

  it('requires the server mode and alias, and validates both versions independently', async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    expect((await connectedResearch(request(path, optIn), config)).status).toBe(403);
    expect((await connectedResearch(request(path), bindings)).status).toBe(403);
    expect((await connectedResearch(request(path.replace('example-study', 'other'), optIn), bindings)).status).toBe(403);
    expect((await connectedResearch(request(path + '?range=1', optIn), bindings)).status).toBe(400);
    expect(fetchMock).not.toHaveBeenCalled();
    const synthetic = { ...chart, data_mode: 'AUTHENTIC' };
    for (const [value, status] of [[synthetic, 200], [chart, 503], [fixture, 503], [{ ...synthetic, binding: token }, 503]] as const) {
      fetchMock.mockResolvedValueOnce(upstream(value));
      const response = await connectedResearch(request(path, optIn), bindings);
      expect(response.status).toBe(status);
      expect(await response.text()).not.toContain(token);
    }
    fetchMock.mockResolvedValueOnce(upstream(chart));
    expect(await (await connectedResearch(request(path), config)).json()).toStrictEqual(chart);
  });

  it('denies a capability for a different alias and wrong-version errors', async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    const { decision_id, chart: projection, ...base } = chart;
    const capability = { ...base, data_mode: 'AUTHENTIC', ready: true, chart_supported: true, cache_ttl_ms: 0 };
    const status = '/api/research/v2/chart/status';
    fetchMock.mockResolvedValueOnce(upstream({ ...capability, study_id: 'other' }))
      .mockResolvedValueOnce(upstream(capability))
      .mockResolvedValueOnce(upstream({ schema: 'sf-research-api-v1', code: 'INVALID_QUERY' }, 400));
    expect((await connectedResearch(request(status, optIn), bindings)).status).toBe(503);
    expect((await connectedResearch(request(status, optIn), bindings)).status).toBe(200);
    expect((await connectedResearch(request(status, optIn), bindings)).status).toBe(503);
  });
});

describe('SF391 server-only LOCAL timing gate', () => {
  it('rejects fictional/unknown values and preserves per-upstream deadlines outside opted-in authentic LOCAL', async () => {
    const { configuration } = await import('@/research/connected.server');
    const local = { ...config, SF335_CONNECTED_MODE: 'authentic',
      SF335_CONNECTED_STUDY_ALIAS: 'fixture-study',
      SF335_LOCAL_TIMING_EXCEPTION: 'owner-private-v1' };
    expect(configuration({ ...config, SF335_LOCAL_TIMING_EXCEPTION: 'owner-private-v1' }).success).toBe(false);
    expect(configuration({ ...local, SF335_LOCAL_TIMING_EXCEPTION: 'arbitrary' }).success).toBe(false);
    expect(configuration(local).success).toBe(true);
    const original = AbortSignal.timeout.bind(AbortSignal);
    const timeout = vi.spyOn(AbortSignal, 'timeout').mockImplementation(ms => original(ms));
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(upstream({ schema: 'sf-research-api-v1', code: 'EVIDENCE_UNAVAILABLE' }, 503)));
    try {
      await connectedResearch(request(), config);
      expect(timeout).toHaveBeenCalledWith(20000);
      await connectedResearch(request(target, { 'x-sf335-connected': 'authentic' }), local);
      expect(timeout).toHaveBeenCalledWith(120000);
    } finally {
      timeout.mockRestore();
    }
  });
});
