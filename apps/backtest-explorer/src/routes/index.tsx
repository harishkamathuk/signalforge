import { createFileRoute } from "@tanstack/react-router";
import { z } from "zod";
import { CaseSelector } from "@/components/explorer/CaseSelector";
import { ExplorerHeader } from "@/components/explorer/ExplorerHeader";
import { ExplorerView } from "@/components/explorer/ExplorerView";
import { getCase } from "@/signalforge/data";
import { parseSelection } from "@/signalforge/selection";

// Selection lives in the URL: the single source of truth for fictional case, profile and path.
const searchSchema = z.object({
  case: z.string().optional(),
  profile: z.string().optional(),
  path: z.string().optional(),
});

export const Route = createFileRoute("/")({
  validateSearch: searchSchema,
  head: () => ({ meta: [{ title: "SignalForge — Backtest Explorer" }] }),
  component: Explorer,
});

function Explorer() {
  const search = Route.useSearch();
  const navigate = Route.useNavigate();
  const sel = parseSelection(search);
  const fcase = getCase(sel.caseId);
  const set = (next: Partial<typeof sel>) => {
    const s = { ...sel, ...next };
    void navigate({ to: ".", search: { case: s.caseId, profile: s.profile, path: s.path }, replace: true, resetScroll: false });
  };
  return (
    <div className="min-h-screen bg-background text-foreground">
      <ExplorerHeader />
      <ExplorerView fcase={fcase} path={sel.path} profile={sel.profile}
        onProfile={(profile) => set({ profile })} onPath={(path) => set({ path })}
        selector={<CaseSelector value={sel.caseId} onChange={(caseId) => set({ caseId, path: "OHLC" })} />} />
    </div>
  );
}
