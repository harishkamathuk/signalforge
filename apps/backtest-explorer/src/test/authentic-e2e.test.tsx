import { spawn, type ChildProcess } from "node:child_process";
import { resolve } from "node:path";
import { once } from "node:events";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ExplorerView } from "@/components/explorer/ExplorerView";
import { admitAuthenticPresentation } from "@/signalforge/authentic-presentation";

// Only the test process can launch the synthetic provider. The production
// launcher has no such mode. The actual built Nitro server and fixed proxy are used.
const enabled = process.env["SF335_PRODUCTION_E2E"] === "1";
function stop(child: ChildProcess | undefined) {
  if (child && child.exitCode === null) child.kill("SIGTERM");
}
const delay = (ms: number) => new Promise(resolve => setTimeout(resolve, ms));

describe("built Atlas integration", () => {
  it.runIf(enabled)("loads Python projection through the real Node API and renders the admitted chart view", async () => {
    const root = resolve(process.cwd(), "../..");
    const python = spawn("python", [resolve(root, "tests/integration/explorer/fixture_server.py")],
      { cwd: root, stdio: ["ignore", "pipe", "pipe"] });
    let node: ChildProcess | undefined;
    try {
      const [raw] = await Promise.race([once(python.stdout, "data"), delay(20000).then(() => { throw new Error("Fixture startup timeout"); })]);
      const port = String(raw).trim();
      expect(port).toMatch(/^\d{1,5}$/);
      node = spawn("node", [".output/server/index.mjs"], { env: {
        ...process.env, HOST: "127.0.0.1", PORT: "4174", NODE_ENV: "production",
        SF335_BACKEND_ORIGIN: "http://127.0.0.1:" + port, SF335_INTERNAL_TOKEN: "a".repeat(64),
      }, stdio: "ignore" });
      const origin = "http://127.0.0.1:4174";
      let shell: Response | undefined;
      for (let i = 0; i < 60; i++) {
        try { shell = await fetch(origin + "/authentic", { signal: AbortSignal.timeout(500) }); break; }
        catch { await delay(100); }
      }
      expect(shell?.status).toBe(200);
      const html = await shell!.text();
      expect(html).toContain("Checking local evidence authority");
      expect(html).not.toContain("102.2500");
      const response = await fetch(origin + "/api/atlas/evidence", {
        headers: { "X-SF335-View": "1" }, signal: AbortSignal.timeout(5000),
      });
      expect(response.status).toBe(200);
      expect(response.headers.get("cache-control")).toContain("no-store");
      const view = admitAuthenticPresentation(await response.json());
      const markup = renderToStaticMarkup(<ExplorerView fcase={view} path="OHLC" profile="REFERENCE"
        onProfile={() => undefined} onPath={() => undefined} selector="One approved IS decision" />);
      expect(markup).toContain("Admitted traded-source UTC candles");
      expect(markup).toContain("One approved IS decision");
      expect(view.outcomes.REFERENCE.OHLC.actionable).toBe(true);
      expect(markup).toContain("price-chart");
      const denied = await fetch(origin + "/api/atlas/evidence?file=anything", { headers: { "X-SF335-View": "1" } });
      expect(denied.status).toBe(404);
      stop(python);
      await once(python, "exit");
      const unavailable = await fetch(origin + "/api/atlas/evidence", { headers: { "X-SF335-View": "1" } });
      expect(unavailable.status).toBe(503);
    } finally { stop(node); stop(python); }
  }, 45000);
});
