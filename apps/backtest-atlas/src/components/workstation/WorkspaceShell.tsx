import { Link, useNavigate, useLocation } from '@tanstack/react-router';
import { Activity, ArrowUpRight, BarChart3, ChevronDown, ChevronRight, Database, FlaskConical, Layers3, LayoutDashboard, PanelLeftClose, PanelLeftOpen, ShieldCheck } from 'lucide-react';
import { useEffect, useState, type ReactNode } from 'react';
import { Button } from '@/components/ui/button';
import { useWorkspace } from './shared';
import { cn } from '@/lib/utils';

const navigation = [
  { to: '/overview', label: 'Overview', icon: LayoutDashboard },
  { to: '/', label: 'Trading Decisions', icon: BarChart3 },
  { to: '/scenario-analysis', label: 'Scenario Analysis', icon: Layers3 },
  { to: '/studies', label: 'Backtest Studies', icon: FlaskConical },
  { to: '/diagnostics', label: 'Data & Diagnostics', icon: Database },
] as const;

export function WorkspaceShell({ children }: { children: ReactNode }) {
  const { studies, study, studyId } = useWorkspace();
  const navigate = useNavigate();
  const pathname = useLocation({ select: (location) => location.pathname });
  const page = navigation.find((item) => item.to === pathname)?.to ?? '/';
  const pageLabel = navigation.find((item) => item.to === page)?.label ?? 'Trading Decisions';
  const [collapsed, setCollapsed] = useState(false);
  const [hydrated, setHydrated] = useState(false);
  useEffect(() => { setHydrated(true); }, []);
  return (
    <div className={cn('dark workstation bg-background text-foreground', collapsed && 'nav-collapsed')}>
      <aside className="workspace-nav flex flex-col border-r bg-sidebar">
        <Link to="/" search={{ study: studyId }} className="flex h-[72px] shrink-0 items-center gap-2.5 border-b px-5" aria-label="SignalForge home">
          <div className="flex size-8 shrink-0 items-center justify-center rounded bg-primary text-primary-foreground"><Activity className="size-5" strokeWidth={2.4} /></div>
          <div className="nav-copy"><div className="text-lg font-semibold">SignalForge<span className="text-primary">.</span></div><div className="mt-0.5 text-[10px] uppercase text-muted-foreground">Research workstation</div></div>
        </Link>
        <div className="nav-copy px-5 pb-3 pt-7 text-[10px] font-medium uppercase text-muted-foreground">Workspace</div>
        <nav aria-label="Main navigation" className="space-y-1 px-2.5">
          {navigation.map(({ to, label, icon: Icon }) => (
            <Link key={to} to={to} search={{ study: studyId }} activeOptions={{ exact: true }} title={label} className="nav-item flex h-10 items-center gap-3 rounded px-3 text-[12px] text-muted-foreground transition-colors hover:bg-accent hover:text-foreground" activeProps={{ className: 'nav-item-active' }}>
              <Icon className="size-[17px] shrink-0" /><span className="nav-copy">{label}</span>
            </Link>
          ))}
        </nav>
        <div className="nav-copy mt-8 px-5 text-[10px] uppercase text-muted-foreground">Active study</div>
        <div className="nav-copy mx-5 mt-3 border-l border-primary/40 pl-3"><div className="text-xs">{study?.name}</div><div className="mt-1 font-mono text-[10px] text-muted-foreground">{study?.instrument} · {study?.version}</div></div>
        <div className="mt-auto px-4 pb-4 pt-8">
          <div className="nav-copy mb-5 border-t pt-4 text-[11px] leading-relaxed text-muted-foreground"><div className="mb-1 flex items-center gap-2 text-primary"><ShieldCheck className="size-3.5" /> Local research only</div>No live orders. No external data.</div>
          <div className="flex items-center justify-between gap-2"><span className="nav-copy font-mono text-[10px] text-muted-foreground">ATLAS / v0.2</span><Button variant="ghost" size="icon" className="size-7 text-muted-foreground" aria-label={collapsed ? 'Expand navigation' : 'Collapse navigation'} title={collapsed ? 'Expand navigation' : 'Collapse navigation'} onClick={() => setCollapsed(!collapsed)}>{collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}</Button></div>
        </div>
      </aside>
      <div className="min-w-0">
        <header className="flex min-h-[72px] flex-wrap items-center justify-between gap-3 border-b bg-sidebar px-5 lg:px-7">
          <div className="flex items-center gap-2 text-xs"><span className="text-muted-foreground">Research</span><ChevronRight className="size-3 text-muted-foreground" /><span>{pageLabel}</span></div>
          <div className="flex items-center gap-4"><span className="flex items-center gap-1.5 text-[10px] text-primary"><span className="size-1.5 rounded-full bg-primary" />{study?.readiness === 'ready' ? 'FIXTURE DATA' : 'NOT CONNECTED'}</span><label className="relative flex items-center"><select aria-label="Selected backtest study" disabled={!hydrated} value={studyId} className="max-w-[225px] appearance-none rounded border bg-secondary py-2 pl-3 pr-8 text-xs" onChange={(event) => { void navigate({ to: page, search: { study: event.target.value }, replace: true }); }}>
            {studies.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select><ChevronDown className="pointer-events-none absolute right-2 size-3 text-muted-foreground" /></label></div>
        </header>
        {children}
        <footer className="flex flex-wrap items-center justify-between gap-2 border-t px-5 py-3 text-[10px] text-muted-foreground lg:px-7"><span className="flex items-center gap-1.5"><ShieldCheck className="size-3" /> Fictional development data · not historical research</span><a href="/?mode=connected-fictional" className="text-primary">Connected fictional research</a><Link to="/diagnostics" search={{ study: studyId }} className="flex items-center gap-1">Data provenance <ArrowUpRight className="size-3" /></Link></footer>
      </div>
    </div>
  );
}
