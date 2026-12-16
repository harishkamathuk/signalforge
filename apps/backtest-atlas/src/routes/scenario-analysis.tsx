import { Suspense } from 'react';
import { createFileRoute } from '@tanstack/react-router';
import { schema as z } from '@/lib/csp-validation';
import { WorkspaceShell } from '@/components/workstation/WorkspaceShell';
import { ScenarioAnalysis } from '@/components/workstation/ScenarioPages';
import { workspaceQuery } from '@/research/queries';
import { resolveStudy } from '@/research/selection';

export const Route = createFileRoute('/scenario-analysis')({
  validateSearch: z.object({ study: z.string().optional().catch(undefined) }),
  loaderDeps: ({ search }) => ({ studyId: resolveStudy(search.study) }),
  loader: ({ context, deps }) => context.queryClient.ensureQueryData(workspaceQuery(deps.studyId)),
  head: () => ({ meta: [{ title: 'SignalForge — Scenario Analysis' }] }),
  component: Page,
});

function Page() {
  return <Suspense fallback={<p role="status" className="p-6">Loading fictional workspace…</p>}>
    <WorkspaceShell><ScenarioAnalysis /></WorkspaceShell>
  </Suspense>;
}
