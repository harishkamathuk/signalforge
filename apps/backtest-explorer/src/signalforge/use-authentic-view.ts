import { useEffect, useState } from "react";
import type { ExplorerCase } from "./types";
import { admitAuthenticPresentation } from "./authentic-presentation";

export type AuthenticState = { status: "LOADING" | "UNAVAILABLE" } | { status: "READY"; view: ExplorerCase };

export function useAuthenticView(): AuthenticState {
  const [state, setState] = useState<AuthenticState>({ status: "LOADING" });
  useEffect(() => {
    let active = true;
    let request: AbortController | undefined;
    const clear = () => { request?.abort(); request = undefined; };
    const load = async () => {
      clear();
      if (document.visibilityState !== "visible") {
        setState({ status: "UNAVAILABLE" });
        return;
      }
      const current = new AbortController();
      request = current;
      const timeout = window.setTimeout(() => {
        current.abort();
        if (active && request === current) setState({ status: "UNAVAILABLE" });
      }, 5000);
      try {
        const response = await fetch("/api/atlas/evidence", {
          headers: { "X-SF335-View": "1" }, credentials: "omit", cache: "no-store",
          redirect: "error", signal: current.signal,
        });
        if (!response.ok) throw new Error("Unavailable");
        const input: unknown = await response.json();
        const view = admitAuthenticPresentation(input);
        if (active && request === current && !current.signal.aborted && document.visibilityState === "visible")
          setState({ status: "READY", view });
      } catch {
        if (active && request === current) setState({ status: "UNAVAILABLE" });
      } finally { window.clearTimeout(timeout); }
    };
    const hide = () => { clear(); setState({ status: "UNAVAILABLE" }); };
    const visibility = () => {
      hide();
      if (document.visibilityState === "visible") void load();
    };
    void load();
    const interval = window.setInterval(() => { if (document.visibilityState === "visible") void load(); }, 15000);
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener("focus", visibility);
    window.addEventListener("pagehide", hide);
    window.addEventListener("pageshow", visibility);
    return () => {
      active = false; clear(); window.clearInterval(interval);
      document.removeEventListener("visibilitychange", visibility);
      window.removeEventListener("focus", visibility);
      window.removeEventListener("pagehide", hide);
      window.removeEventListener("pageshow", visibility);
    };
  }, []);
  return state;
}
