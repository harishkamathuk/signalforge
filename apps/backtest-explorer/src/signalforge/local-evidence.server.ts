const origin = "http://127.0.0.1:4174";
const error = '{"schema":"sf335-error-v1","code":"EVIDENCE_UNAVAILABLE"}';
const headers = { "Content-Type": "application/json", "Cache-Control": "no-store, private",
  "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY" };
const maximum = 256 * 1024;
const deny = (status: number) => new Response(error, { status, headers });

// No arbitrary URLs, incoming headers or paths are forwarded. The internal
// token is resolved only in the production server, never through VITE_*.
export async function localEvidence(request: Request): Promise<Response> {
  const url = new URL(request.url);
  if (request.method !== "GET") return deny(405);
  if (url.origin !== origin || url.pathname !== "/api/atlas/evidence" || url.search
    || request.body !== null || ![null, "0"].includes(request.headers.get("content-length"))
    || request.headers.has("transfer-encoding")
    || request.headers.get("host") !== "127.0.0.1:4174"
    || request.headers.get("x-sf335-view") !== "1"
    || ![null, origin].includes(request.headers.get("origin"))
    || ![null, "same-origin"].includes(request.headers.get("sec-fetch-site"))) return deny(404);
  const backend = process.env["SF335_BACKEND_ORIGIN"], token = process.env["SF335_INTERNAL_TOKEN"];
  if (process.env["NODE_ENV"] !== "production" || !backend || !/^http:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/.test(backend)
    || !token || !/^[a-f0-9]{64}$/.test(token)) return deny(404);
  try {
    const started = performance.now(), wallStarted = Date.now();
    const result = await fetch(backend + "/v1/view", {
      headers: { Authorization: "Bearer " + token }, redirect: "error", cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    if (result.status !== 200 || !result.body || !result.headers.get("content-type")?.startsWith("application/json")) {
      await result.body?.cancel();
      return deny(503);
    }
    const ttl = result.headers.get("x-sf335-view-ttl-ms");
    if (ttl === null || !/^\d{1,5}$/.test(ttl) || Number(ttl) <= 0 || Number(ttl) > 15000) {
      await result.body.cancel(); return deny(503);
    }
    const reader = result.body.getReader();
    const chunks: Uint8Array[] = [];
    let size = 0;
    try {
      for (;;) {
        const next = await reader.read();
        if (next.done) break;
        size += next.value.byteLength;
        if (size > maximum) { await reader.cancel(); return deny(503); }
        chunks.push(next.value);
      }
    } finally { reader.releaseLock(); }
    if (!size) return deny(503);
    const body = new Uint8Array(size);
    let offset = 0;
    for (const chunk of chunks) { body.set(chunk, offset); offset += chunk.byteLength; }
    const remaining = Math.floor(Number(ttl) - Math.max(performance.now() - started, Date.now() - wallStarted));
    if (remaining <= 0) return deny(503);
    return new Response(body, { status: 200, headers: { ...headers, "X-SF335-View-TTL-Ms": String(remaining) } });
  } catch { return deny(503); }
}
