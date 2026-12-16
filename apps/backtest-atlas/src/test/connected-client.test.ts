import { afterEach, describe, expect, it, vi } from 'vitest';
import { loadConnected } from '@/research/connected-client';

afterEach(() => vi.unstubAllGlobals());

describe('connected composite identity', () => {
  it('denies an explicit timestamp without a study before making any read', async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    await expect(loadConnected({
      study: null, decision: '2025-10-31T00:05:00+00:00',
      query: 'sort=newest&limit=50', cursor: null,
    }, new AbortController().signal)).rejects.toMatchObject({ code: 'INVALID_SELECTION' });
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
