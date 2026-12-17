// JSON.parse silently keeps the last duplicate. Scan complete string tokens first,
// including escaped member names, then let the native parser enforce grammar.
export function strictJson(text: string): unknown {
  const objects: Set<string>[] = [];
  for (const match of text.matchAll(/"(?:[^"\\]|\\.)*"|[{}]/g)) {
    const token = match[0];
    if (token === '{') objects.push(new Set());
    else if (token === '}') objects.pop();
    else if (/^\s*:/.test(text.slice(match.index + token.length))) {
      const keys = objects.at(-1);
      const key: unknown = JSON.parse(token);
      if (!keys || typeof key !== 'string' || keys.has(key)) throw new Error('INVALID_RESPONSE');
      keys.add(key);
    }
  }
  return JSON.parse(text);
}

export async function readWire(response: Response): Promise<unknown> {
  if (!response.body || response.redirected || ![200, 400, 403, 405, 503].includes(response.status)
      || !/^application\/json(?:;\s*charset=utf-8)?$/i.test(response.headers.get('content-type') ?? '')
      || response.headers.get('cache-control') !== 'no-store, private') throw new Error('INVALID_RESPONSE');
  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8', { fatal: true });
  let text = '', size = 0;
  try {
    for (;;) {
      const part = await reader.read();
      if (part.done) break;
      size += part.value.byteLength;
      if (size > 256 * 1024) throw new Error('INVALID_RESPONSE');
      text += decoder.decode(part.value, { stream: true });
    }
    return strictJson(text + decoder.decode());
  } finally {
    await reader.cancel();
    reader.releaseLock();
  }
}
