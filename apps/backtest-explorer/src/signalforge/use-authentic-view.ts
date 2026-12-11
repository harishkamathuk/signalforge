import { useEffect, useState } from "react";
import type { ExplorerCase } from "./types";
import { admitAuthenticPresentation } from "./authentic-presentation";

export type AuthenticState = { status: "LOADING" | "UNAVAILABLE" } | { status: "READY"; view: ExplorerCase };

export function useAuthenticView(): AuthenticState {
  const [state, setState] = useState<AuthenticState>({ status: "LOADING" });
  useEffect(() => {
    let active = true;
    let request: AbortController | undefined;
    let expiry: number | undefined;
    const clearExpiry = () => { if (expiry !== undefined) window.clearTimeout(expiry); expiry = undefined; };
    const unavailable = () => { clearExpiry(); setState({ status: "UNAVAILABLE" }); };
    const clear = () => { request?.abort(); request = undefined; };
    const load = async () => {
      clear();
      if (document.visibilityState !== "visible") {
        setState({ status: "UNAVAILABLE" });
        return;
      }
      const started = performance.now(), wallStarted = Date.now();
      const current = new AbortController();
      request = current;
      const timeout = window.setTimeout(() => {
        current.abort();
        if (active && request === current) unavailable();
      }, 5000);
      try {
        const response = await fetch("/api/atlas/evidence", {
          headers: { "X-SF335-View": "1" }, credentials: "omit", cache: "no-store",
          redirect: "error", signal: current.signal,
        });
        const ttl = response.headers.get("x-sf335-view-ttl-ms");
        if (!response.ok || ttl === null || !/^\d{1,5}$/.test(ttl) || Number(ttl) <= 0 || Number(ttl) > 15000)
          throw new Error("Unavailable");
        const input: unknown = await response.json();
        const view = admitAuthenticPresentation(input);
        const remaining = Math.floor(Number(ttl) - Math.max(performance.now() - started, Date.now() - wallStarted));
        if (active && request === current && !current.signal.aborted && document.visibilityState === "visible") {
          if (remaining <= 0) throw new Error("Expired");
          clearExpiry();
          expiry = window.setTimeout(() => unavailable(), remaining);
          setState({ status: "READY", view });
        }
      } catch {
        if (active && request === current) unavailable();
      } finally { window.clearTimeout(timeout); }
    };
    const hide = () => { clear(); unavailable(); };
    const visibility = () => {
      hide();
      if (document.visibilityState === "visible") void load();
    };
    void load();
    const interval = window.setInterval(() => { if (document.visibilityState === "visible") void load(); }, 10000);
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener("focus", visibility);
    window.addEventListener("pagehide", hide);
    window.addEventListener("pageshow", visibility);
    return () => {
      active = false; clear(); clearExpiry(); window.clearInterval(interval);
      document.removeEventListener("visibilitychange", visibility);
      window.removeEventListener("focus", visibility);
      window.removeEventListener("pagehide", hide);
      window.removeEventListener("pageshow", visibility);
    };
  }, []);
  return state;
}
