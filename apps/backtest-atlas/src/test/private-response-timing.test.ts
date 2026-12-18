import { describe, expect, it, afterEach } from 'vitest';
import { privateResponse } from '@/research/privacy.server';
import { connectedTiming, DEFAULT_CONNECTED_TIMING, OWNER_LOCAL_CONNECTED_TIMING } from '@/research/connected-timing';

afterEach(() => document.documentElement.removeAttribute('data-sf335-local-timing'));

describe('SF391 authenticated LOCAL shell timing', () => {
  it('injects a non-secret exact marker only when opted-in, preserving CSP and no-store', async () => {
    const html = '<!doctype html><html lang="en"><head></head><body><script>void 0</script></body></html>';
    const make = () => new Response(html, { headers: { 'content-type': 'text/html' } });
    const standard = await privateResponse(make());
    expect(await standard.text()).not.toContain('data-sf335-local-timing');
    const local = await privateResponse(make(), true);
    const body = await local.text();
    expect(body).toContain('data-sf335-local-timing="owner-private-v1"');
    expect(body).toContain('<script nonce="');
    expect(local.headers.get('cache-control')).toBe('no-store, private');
    expect(local.headers.get('content-security-policy')).toContain("default-src 'self'");
  });

  it('selects a predefined profile only for the exact marker', () => {
    expect(connectedTiming()).toBe(DEFAULT_CONNECTED_TIMING);
    document.documentElement.setAttribute('data-sf335-local-timing', 'owner-private-v1');
    expect(connectedTiming()).toBe(OWNER_LOCAL_CONNECTED_TIMING);
    expect(connectedTiming().evidenceLeaseMs).toBe(65 * 60_000);
    document.documentElement.setAttribute('data-sf335-local-timing', '9999999999');
    expect(connectedTiming()).toBe(DEFAULT_CONNECTED_TIMING);
  });
});
