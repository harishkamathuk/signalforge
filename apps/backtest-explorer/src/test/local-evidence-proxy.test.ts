import { afterEach, describe, expect, it, vi } from "vitest";
import { localEvidence } from "@/signalforge/local-evidence.server";

const origin = "http://127.0.0.1:4174";
const endpoint = origin + "/api/atlas/evidence";
const headers = { host: "127.0.0.1:4174", "X-SF335-View": "1" };
afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); });
describe("fixed loopback proxy", () => {
  it("forwards only the fixed request to the private backend and bounds its response", async () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("SF335_BACKEND_ORIGIN", "http://127.0.0.1:5555");
    vi.stubEnv("SF335_INTERNAL_TOKEN", "a".repeat(64));
    const transport = vi.fn().mockResolvedValue(new Response("{}", { headers: { "Content-Type": "application/json", "X-SF335-View-TTL-Ms": "15000" } }));
    vi.stubGlobal("fetch", transport);
    const response = await localEvidence(new Request(endpoint, { headers: { ...headers, cookie: "private" } }));
    expect(response.status).toBe(200);
    expect(response.headers.get("cache-control")).toBe("no-store, private");
    expect(transport.mock.calls[0]?.[0]).toBe("http://127.0.0.1:5555/v1/view");
    expect(transport.mock.calls[0]?.[1].headers).toEqual({ Authorization: "Bearer " + "a".repeat(64) });
    transport.mockResolvedValue(new Response("x".repeat(256 * 1024 + 1), { headers: { "Content-Type": "application/json", "X-SF335-View-TTL-Ms": "15000" } }));
    expect((await localEvidence(new Request(endpoint, { headers }))).status).toBe(503);
  });
  it("denies missing authority, arbitrary query, cross-origin and non-loopback backend", async () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("SF335_BACKEND_ORIGIN", "https://example.invalid");
    vi.stubEnv("SF335_INTERNAL_TOKEN", "a".repeat(64));
    const transport = vi.fn();
    vi.stubGlobal("fetch", transport);
    for (const request of [
      new Request(endpoint, { headers }),
      new Request(endpoint + "?file=private", { headers }),
      new Request(endpoint, { headers: { ...headers, origin: "https://example.invalid" } }),
      new Request(endpoint, { headers, method: "POST" }),
      new Request(endpoint),
    ]) expect((await localEvidence(request)).status).toBeGreaterThanOrEqual(400);
    expect(transport).not.toHaveBeenCalled();
  });
});

// Readiness does not retrieve the admitted payload or accept browser credentials.
describe("launcher readiness", () => {
  it("requires the private transport token and returns only a fresh instance", async () => {
    const { localReadiness } = await import("@/signalforge/local-evidence.server");
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("SF335_BACKEND_ORIGIN", "http://127.0.0.1:5555");
    vi.stubEnv("SF335_INTERNAL_TOKEN", "a".repeat(64));
    vi.stubEnv("SF335_STARTUP_ID", "b".repeat(32));
    const transport = vi.fn().mockResolvedValue(new Response("{}"));
    vi.stubGlobal("fetch", transport);
    const readyEndpoint = origin + "/api/atlas/ready";
    for (const request of [
      new Request(readyEndpoint, { headers: { host: "127.0.0.1:4174" } }),
      new Request(readyEndpoint + "?file=secret", { headers: { host: "127.0.0.1:4174", "X-SF335-Ready": "a".repeat(64) } }),
      new Request(readyEndpoint, { headers: { host: "127.0.0.1:4174", "X-SF335-Ready": "a".repeat(64), origin } }),
    ]) expect((await localReadiness(request)).status).toBe(404);
    expect(transport).not.toHaveBeenCalled();
    const response = await localReadiness(new Request(readyEndpoint, { headers: {
      host: "127.0.0.1:4174", "X-SF335-Ready": "a".repeat(64),
    } }));
    expect(await response.json()).toEqual({ schema: "sf335-ready-v1", instance: "b".repeat(32) });
    expect(transport.mock.calls[0]?.[0]).toBe("http://127.0.0.1:5555/v1/ready");
    expect(response.headers.get("cache-control")).toContain("no-store");
  });
});
