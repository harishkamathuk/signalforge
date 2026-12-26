import { useState, type ReactNode } from 'react';
import {
  Activity,
  BarChart3,
  ChevronRight,
  Database,
  FlaskConical,
  Layers3,
  LayoutDashboard,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import type { ConnectedSnapshot } from '@/research/connected-client';
import { ConnectedAssurance, type AssuranceInput } from './ConnectedAssurance';
import { cn } from '@/lib/utils';

export type ConnectedView = 'overview' | 'decisions' | 'scenario-analysis' | 'studies' | 'diagnostics';

const navigation: ReadonlyArray<{ id: ConnectedView; label: string; icon: typeof BarChart3 }> = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'decisions', label: 'Trading Decisions', icon: BarChart3 },
  { id: 'scenario-analysis', label: 'Scenario Analysis', icon: Layers3 },
  { id: 'studies', label: 'Backtest Studies', icon: FlaskConical },
  { id: 'diagnostics', label: 'Data & Diagnostics', icon: Database },
];

export function ConnectedShell({
  authentic,
  view,
  onView,
  snapshot,
  assurance,
  active,
  onRefresh,
  onResetSelection,
  children,
}: {
  authentic: boolean;
  view: ConnectedView;
  onView: (next: ConnectedView) => void;
  snapshot: ConnectedSnapshot | null;
  assurance?: AssuranceInput;
  active: boolean;
  onRefresh?: () => void;
  onResetSelection?: () => void;
  children: ReactNode;
}) {
  const [collapsed, setCollapsed] = useState(false);
  const pageLabel = navigation.find(item => item.id === view)?.label ?? 'Trading Decisions';
  const study = snapshot?.study ?? null;

  return (
    <div className={cn('dark workstation bg-background text-foreground', collapsed && 'nav-collapsed')}>
      <aside className="workspace-nav flex flex-col border-r bg-sidebar">
        <button
          type="button"
          onClick={() => onView('decisions')}
          className="flex h-[72px] shrink-0 items-center gap-2.5 border-b px-5 text-left"
          aria-label="SignalForge home"
        >
          <div className="flex size-8 shrink-0 items-center justify-center rounded bg-primary text-primary-foreground">
            <Activity className="size-5" strokeWidth={2.4} />
          </div>
          <div className="nav-copy">
            <div className="text-lg font-semibold">SignalForge<span className="text-primary">.</span></div>
            <div className="mt-0.5 text-[10px] uppercase text-muted-foreground">Research workstation</div>
          </div>
        </button>

        <div className="nav-copy px-5 pb-3 pt-7 text-[10px] font-medium uppercase text-muted-foreground">Workspace</div>
        <nav aria-label="Connected workspace navigation" className="space-y-1 px-2.5">
          {navigation.map(({ id, label, icon: Icon }) => {
            const current = view === id;
            return (
              <button
                key={id}
                type="button"
                title={label}
                aria-current={current ? 'page' : undefined}
                onClick={() => onView(id)}
                className={cn(
                  'nav-item flex h-10 w-full items-center gap-3 rounded px-3 text-left text-[12px] text-muted-foreground transition-colors hover:bg-accent hover:text-foreground',
                  current && 'nav-item-active',
                )}
              >
                <Icon className="size-[17px] shrink-0" />
                <span className="nav-copy">{label}</span>
              </button>
            );
          })}
        </nav>

        <div className="nav-copy mt-8 px-5 text-[10px] uppercase text-muted-foreground">Bound study</div>
        <div className="nav-copy mx-5 mt-3 border-l border-primary/40 pl-3">
          <div className="break-all text-xs font-medium">{study ? study.study_id : 'Pending connection'}</div>
          <div className="mt-1 font-mono text-[10px] text-muted-foreground">
            {study?.strategy_id
              ? `${study.strategy_id} · ${study.strategy_version ?? 'v?'}`
              : authentic ? 'AUTHENTIC · IS only' : 'FICTIONAL · IS only'}
          </div>
        </div>

        <div className="mt-auto px-4 pb-4 pt-8">
          <div className="nav-copy mb-5 border-t pt-4 text-[11px] leading-relaxed text-muted-foreground">
            <div className="mb-1 flex items-center gap-2 text-primary">
              <ShieldCheck className="size-3.5" /> Local research only
            </div>
            No live orders. OOS sealed. Modeled R withheld.
          </div>
          <div className="flex items-center justify-between gap-2">
            <span className="nav-copy font-mono text-[10px] text-muted-foreground">ATLAS / v0.2</span>
            <Button
              variant="ghost"
              size="icon"
              className="size-7 text-muted-foreground"
              aria-label={collapsed ? 'Expand navigation' : 'Collapse navigation'}
              title={collapsed ? 'Expand navigation' : 'Collapse navigation'}
              onClick={() => setCollapsed(!collapsed)}
            >
              {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
            </Button>
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-col">
        <header className="flex min-h-[72px] flex-wrap items-center justify-between gap-3 border-b bg-sidebar px-5 lg:px-7">
          <div className="flex items-center gap-2 text-xs">
            <span className="text-muted-foreground">Research</span>
            <ChevronRight className="size-3 text-muted-foreground" />
            <span className="font-medium">{pageLabel}</span>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <span className="flex items-center gap-1.5 text-[10px] font-medium text-primary">
              <span className="size-1.5 rounded-full bg-primary" />
              {authentic ? 'CONNECTED AUTHENTIC · IS ONLY' : 'CONNECTED FICTIONAL · IS ONLY'}
            </span>
            <ConnectedAssurance input={assurance ?? {
              snapshot, failure: null, active, revalidating: false, leaseExpired: false,
              lastValidatedAt: null, renewalScope: 'FULL', selectedDecision: null,
            }} />
            {onRefresh && (
              <Button variant="outline" size="sm" className="h-8 gap-1.5 text-xs" onClick={onRefresh} disabled={!active}>
                <RefreshCw className="size-3" />Revalidate
              </Button>
            )}
            {onResetSelection && (
              <Button variant="outline" size="sm" className="h-8 text-xs" onClick={onResetSelection}>
                Clear requested selection
              </Button>
            )}
            {!authentic && (
              <a className="rounded border bg-secondary px-3 py-1.5 text-xs" href="/">
                Switch to fixture mode
              </a>
            )}
          </div>
        </header>

        <div className="min-w-0 flex-1">{children}</div>

        <footer className="flex flex-wrap items-center justify-between gap-2 border-t px-5 py-3 text-[10px] text-muted-foreground lg:px-7">
          <span className="flex items-center gap-1.5">
            <ShieldCheck className="size-3" />
            {authentic
              ? 'Saved IS research · SCENARIO_CONDITIONED · execution_valid=false · Modeled R withheld · OOS sealed'
              : 'Fictional PostgreSQL research, not historical observations or executable trading evidence.'}
          </span>
          <button type="button" onClick={() => onView('diagnostics')} className="text-primary underline-offset-2 hover:underline">
            Data & Diagnostics
          </button>
        </footer>
      </div>
    </div>
  );
}
