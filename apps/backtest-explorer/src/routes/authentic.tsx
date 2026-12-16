import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import { ExplorerHeader } from "@/components/explorer/ExplorerHeader";
import { ExplorerView } from "@/components/explorer/ExplorerView";
import { useAuthenticView } from "@/signalforge/use-authentic-view";
import type { ExecutionProfile, PricePath } from "@/signalforge/types";

export const Route = createFileRoute("/authentic")({
  head: () => ({ meta: [{ title: "SignalForge — Owner-private IS Explorer" }] }),
  component: AuthenticExplorer,
});

function AuthenticExplorer() {
  const state = useAuthenticView();
  const [profile, setProfile] = useState<ExecutionProfile>("REFERENCE");
  const [path, setPath] = useState<PricePath>("OHLC");
  return <div className="min-h-screen bg-background text-foreground">
    <ExplorerHeader authentic />
    {state.status === "READY"
      ? <ExplorerView fcase={state.view} profile={profile} path={path} onProfile={setProfile} onPath={setPath}
        selector={<h2 className="text-sm font-semibold">One approved IS decision</h2>} />
      : <main className="mx-auto max-w-[1400px] p-6" role="status">
          {state.status === "LOADING" ? "Checking local evidence authority…" : "Authentic evidence unavailable."}
        </main>}
  </div>;
}
