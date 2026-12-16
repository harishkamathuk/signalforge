import { Suspense } from 'react';
import { createFileRoute } from '@tanstack/react-router';
import { schema as z } from '@/lib/csp-validation';
import { WorkspaceShell } from '@/components/workstation/WorkspaceShell';
import { DataDiagnostics } from '@/components/workstation/ScenarioPages';
import { workspaceQuery } from '@/research/queries';
import { resolveStudy } from '@/research/selection';

export const Route = createFileRoute('/diagnostics')({
  validateSearch: z.object({ study: z.string().optional().catch(undefined) }),
  loaderDeps: ({ search }) => ({ studyId: resolveStudy(search.study) }),
  loader: ({ context, deps }) => context.queryClient.ensureQueryData(workspaceQuery(deps.studyId)),
  head: () => ({ meta: [{ title: 'SignalForge — Data & Diagnostics' }] }),
  component: Page,
});

function Page() {
  return <Suspense fallback={<p role="status" className="p-6">Loading fictional workspace…</p>}>
    <WorkspaceShell><DataDiagnostics /></WorkspaceShell>
  </Suspense>;
}
