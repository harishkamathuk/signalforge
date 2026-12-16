import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useAuthenticView } from "@/signalforge/use-authentic-view";
import { wireFixture } from "./authentic-fixture";

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });
describe("authentic loading", () => {
  it("loads only the fixed API, clears on hidden/revoked, never falls back", async () => {
    const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(wireFixture()), { status: 200, headers: { "X-SF335-View-TTL-Ms": "15000" } }));
    vi.stubGlobal("fetch", fetchMock);
    const { result } = renderHook(useAuthenticView);
    await waitFor(() => expect(result.current.status).toBe("READY"));
    expect(fetchMock.mock.calls[0]?.[0]).toBe("/api/atlas/evidence");
    visibility.mockReturnValue("hidden");
    await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
    expect(result.current.status).toBe("UNAVAILABLE");
    fetchMock.mockResolvedValue(new Response("denied", { status: 503 }));
    visibility.mockReturnValue("visible");
    await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(result.current.status).toBe("UNAVAILABLE"));
  });
  it("clears a valid view when the transport lease expires", async () => {
    vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(wireFixture()), {
      headers: { "X-SF335-View-TTL-Ms": "250" },
    })));
    const { result } = renderHook(useAuthenticView);
    await waitFor(() => expect(result.current.status).toBe("READY"));
    await waitFor(() => expect(result.current.status).toBe("UNAVAILABLE"), { timeout: 1000 });
  });
  it("rejects a stale success that arrives beyond its lease", async () => {
    vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => {
      await new Promise(resolve => setTimeout(resolve, 50));
      return new Response(JSON.stringify(wireFixture()), { headers: { "X-SF335-View-TTL-Ms": "1" } });
    }));
    const { result } = renderHook(useAuthenticView);
    await waitFor(() => expect(result.current.status).toBe("UNAVAILABLE"));
  });
  it("rejects a fictional or invalid response", async () => {
    vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response('{"schema":"fictional"}')));
    const { result } = renderHook(useAuthenticView);
    await waitFor(() => expect(result.current.status).toBe("UNAVAILABLE"));
  });
});
