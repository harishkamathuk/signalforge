import { useSuspenseQuery } from '@tanstack/react-query';
import { useSearch } from '@tanstack/react-router';
import { AlertTriangle, ArrowUpRight } from 'lucide-react';
import type { ReactNode } from 'react';
import { workspaceQuery } from '@/research/queries';
import { resolveStudy } from '@/research/selection';
import type { ResearchValue } from '@/research/types';

export function useWorkspace() {
  const search = useSearch({ strict: false });
  const studyId = resolveStudy(search.study);
  const { data } = useSuspenseQuery(workspaceQuery(studyId));
  const study = data.studies.find((s) => s.id === studyId);
  return { ...data, study, studyId, decisions: data.decisions, inventories: study?.readiness === 'ready' ? data.inventories : [] };
}
export function PageHeading({ section, title, subtitle, children }: { section: string; title: string; subtitle: string; children?: ReactNode }) {
  return <div className="mb-6 flex flex-wrap items-end justify-between gap-4"><div><div className="mb-2 text-[10px] font-medium uppercase text-primary">{section}</div><h1 className="text-2xl font-semibold">{title}</h1><p className="mt-1.5 text-xs leading-relaxed text-muted-foreground">{subtitle}</p></div>{children}</div>;
}
export function UnavailableStudy() {
  return <div className="flex min-h-[360px] flex-col items-center justify-center gap-3 border-y text-center"><AlertTriangle className="size-6 text-pending" /><h2 className="text-lg font-medium">Authentic research is not connected</h2><p className="max-w-lg px-4 text-sm leading-relaxed text-muted-foreground">Production data remains private in WSL. The multi-decision data interface is not implemented. No fictional data is substituted for this study.</p></div>;
}
export function ValueText({ value, suffix = '' }: { value: ResearchValue<number | string>; suffix?: string }) {
  return value.kind === 'value' ? <span className="font-mono">{value.value}{suffix}</span> : <span title={value.reason} className="text-[11px] text-muted-foreground"><span className="capitalize">{value.kind.replace('-', ' ')}</span><span className="ml-1 text-muted-foreground/70">— {value.reason}</span></span>;
}
export function SectionTitle({ children, detail }: { children: ReactNode; detail?: string }) {
  return <div className="mb-4 flex flex-wrap items-center justify-between gap-2"><h2 className="text-sm font-semibold">{children}</h2>{detail && <span className="flex items-center gap-1 text-[11px] text-muted-foreground">{detail}<ArrowUpRight className="size-3" /></span>}</div>;
}
