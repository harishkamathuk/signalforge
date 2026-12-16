export function ExplorerHeader({ authentic = false }: { authentic?: boolean }) {
  return (
    <header className="border-b bg-card">
      <div className="mx-auto flex max-w-[1400px] items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
        <div className="flex min-w-0 items-baseline gap-2">
          <h1 className="truncate text-[15px] font-semibold tracking-tight">
            SignalForge <span className="text-muted-foreground">/</span> Backtest Explorer
          </h1>
          <span className="hidden text-xs text-muted-foreground sm:inline">{authentic ? "Owner-private IS view" : "Fictional research prototype"}</span>
        </div>
        <span className="inline-flex shrink-0 items-center gap-1.5 rounded border border-pending/40 bg-pending-soft px-2 py-0.5 text-[11px] font-medium uppercase tracking-wide text-pending">
          <span className="size-1.5 rounded-full bg-pending" aria-hidden />
          {authentic ? "Authentic mode" : "Fictional data"}
        </span>
      </div>
    </header>
  );
}
