import { useEffect, useRef, useState } from 'react';
import { Crosshair, Maximize2, Minus, Plus, RotateCcw } from 'lucide-react';
import type { IChartApi } from 'lightweight-charts';
import { Button } from '@/components/ui/button';
import { PROFILE_LABEL } from '@/signalforge/data';
import type { FictionalCase, ScenarioOutcome } from '@/signalforge/types';
import { PriceLevelSummary } from './PriceLevelSummary';
import chartNotice from '../../../licenses/lightweight-charts-NOTICE.txt?raw';

// Convert semantic OKLCH tokens to canvas-compatible RGB; chart and UI share one theme.
function chartColors(element: HTMLElement) {
  const styles = getComputedStyle(element);
  const canvas = document.createElement('canvas');
  canvas.width = 1; canvas.height = 1;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Chart color canvas unavailable');
  const color = (name: string) => {
    context.clearRect(0, 0, 1, 1);
    context.fillStyle = styles.getPropertyValue(`--${name}`).trim();
    context.fillRect(0, 0, 1, 1);
    const pixel = context.getImageData(0, 0, 1, 1).data;
    return `rgb(${pixel[0]}, ${pixel[1]}, ${pixel[2]})`;
  };
  return { background: color('card'), text: color('muted-foreground'), grid: color('chart-grid'), border: color('border'), up: color('chart-up'), down: color('chart-down'), signal: color('signal'), trigger: color('pending'), raw: color('neutral-state'), entry: color('foreground'), stop: color('negative'), target: color('positive'), volume: color('chart-volume') };
}
import { populateChart } from './populateChart';
import { loadChartLibrary } from './loadChartLibrary';
export function ScenarioPriceChart({ fcase, outcome }: { fcase: FictionalCase; outcome: ScenarioOutcome }) {
  const container = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const failRef = useRef<(() => void) | null>(null);
  const [crosshair, setCrosshair] = useState(true);
  const crosshairRef = useRef(true);
  const [error, setError] = useState('');
  const [candleInfo, setCandleInfo] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const element = container.current;
    if (!element) return;
    let cancelled = false;
    let observer: ResizeObserver | undefined;
    let frame = 0;
    let ownedChart: IChartApi | undefined;
    const release = () => {
      if (cancelled) return;
      cancelled = true;
      observer?.disconnect();
      cancelAnimationFrame(frame);
      if (chartRef.current === ownedChart) chartRef.current = null;
      if (failRef.current === fail) failRef.current = null;
      ownedChart?.remove();
    };
    const fail = () => {
      if (cancelled) return;
      release();
      setCandleInfo('');
      setError('Chart could not load.');
    };
    failRef.current = fail;
    setError(''); setCandleInfo('');
    loadChartLibrary().then((lc) => {
      if (cancelled) return;
      const colors = chartColors(element);
      const chart = lc.createChart(element, {
        width: element.clientWidth, height: element.clientHeight,
        layout: { background: { color: colors.background }, textColor: colors.text, fontFamily: 'monospace', fontSize: 10, panes: { separatorColor: colors.border } },
        grid: { vertLines: { color: colors.grid }, horzLines: { color: colors.grid } },
        rightPriceScale: { borderColor: colors.border, minimumWidth: 72, scaleMargins: { top: 0.15, bottom: 0.12 } },
        timeScale: { borderColor: colors.border, timeVisible: true, secondsVisible: false, rightOffset: 2 },
        localization: { priceFormatter: (price: number) => price.toLocaleString('en-US', { maximumFractionDigits: 1 }) },
        crosshair: { mode: lc.CrosshairMode.Normal,
          vertLine: { visible: crosshairRef.current, labelVisible: crosshairRef.current },
          horzLine: { visible: crosshairRef.current, labelVisible: crosshairRef.current } },
      });
      ownedChart = chart;
      chartRef.current = chart;
      // RAF avoids ResizeObserver notification loops when the canvas updates its own layout.
      observer = new ResizeObserver(() => {
        if (cancelled) return;
        cancelAnimationFrame(frame);
        frame = requestAnimationFrame(() => {
          if (cancelled) return;
          try { chart.resize(element.clientWidth, element.clientHeight); }
          catch { fail(); }
        });
      });
      observer.observe(element);
      const candles = populateChart(chart, lc, fcase, outcome, colors);
      chart.panes()[1]?.setHeight(64);
      chart.timeScale().fitContent();
      chart.subscribeCrosshairMove((param) => {
        if (cancelled) return;
        const data = param.seriesData.get(candles);
        if (!data || !('open' in data)) { setCandleInfo(''); return; }
        setCandleInfo(`O ${data.open.toLocaleString()}   H ${data.high.toLocaleString()}   L ${data.low.toLocaleString()}   C ${data.close.toLocaleString()}`);
      });
    }).catch(fail);
    return release;
  }, [fcase, outcome, attempt]);
  useEffect(() => {
    crosshairRef.current = crosshair;
    try { chartRef.current?.applyOptions({ crosshair: { vertLine: { visible: crosshair, labelVisible: crosshair }, horzLine: { visible: crosshair, labelVisible: crosshair } } }); }
    catch { failRef.current?.(); }
  }, [crosshair]);
  const zoom = (factor: number) => {
    const chart = chartRef.current; const range = chart?.timeScale().getVisibleLogicalRange();
    if (!chart || !range) return;
    const middle = (range.from + range.to) / 2; const half = (range.to - range.from) * factor / 2;
    chart.timeScale().setVisibleLogicalRange({ from: middle - half, to: middle + half });
  };
  return <section aria-labelledby="chart-heading" className="border-b bg-card">
    <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3"><div className="flex items-center gap-2"><h2 id="chart-heading" className="text-xs font-semibold">BTC / USD</h2><span className="border-l pl-2 font-mono text-[10px] text-muted-foreground">1m</span><span className="rounded bg-secondary px-1.5 py-0.5 text-[9px] text-muted-foreground">{PROFILE_LABEL[outcome.assumptions.profile]} {outcome.assumptions.path}</span></div><div className="flex items-center gap-0.5"><Button variant="ghost" size="icon" className="size-7 text-muted-foreground" title="Zoom in" aria-label="Zoom in" onClick={() => zoom(0.75)}><Plus className="size-3.5" /></Button>
      <Button variant="ghost" size="icon" className="size-7 text-muted-foreground" title="Zoom out" aria-label="Zoom out" onClick={() => zoom(1.3)}><Minus className="size-3.5" /></Button>
      <Button variant="ghost" size="icon" className="size-7 text-muted-foreground" title="Reset chart" aria-label="Reset chart" onClick={() => { chartRef.current?.timeScale().fitContent(); }}><RotateCcw className="size-3.5" /></Button>
      <Button variant="ghost" size="icon" className="size-7 text-muted-foreground" title="Fit all candles" aria-label="Fit all candles" onClick={() => { chartRef.current?.timeScale().fitContent(); }}><Maximize2 className="size-3.5" /></Button><Button variant={crosshair ? 'secondary' : 'ghost'} size="icon" className="size-7" aria-label="Toggle crosshair" title="Toggle crosshair" aria-pressed={crosshair} onClick={() => setCrosshair(!crosshair)}><Crosshair className="size-3.5" /></Button></div></div>
    <div className="h-5 px-4 font-mono text-[9px] text-muted-foreground">{candleInfo || 'Fictional OHLCV · UTC · volume in BTC'}</div>
    <div ref={container} className="price-canvas w-full" data-testid="price-chart" />
    <p aria-label="Chart attribution" className="whitespace-pre-line break-words px-4 py-2 text-xs text-muted-foreground">{chartNotice}</p>
    {error && <div role="alert" className="flex items-center justify-center gap-3 p-4 text-sm text-negative">{error}<Button variant="outline" onClick={() => setAttempt((n) => n + 1)}>Retry chart</Button></div>}
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t px-4 py-2 text-[9px] text-muted-foreground" aria-label="Chart legend">{[['Signal interval', 'bg-signal'], ['Raw trigger', 'bg-pending'], ['Modeled entry', 'bg-foreground'], ['Stop', 'bg-negative'], ['Target', 'bg-positive']].map(([label, color]) => <span key={label} className="flex items-center gap-1.5"><span className={`h-0.5 w-3 ${color ?? ''}`} />{label}</span>)}<span className="ml-auto">Intraminute ordering assumed</span></div>
    <PriceLevelSummary outcome={outcome} decision={fcase.decision} />
  </section>;
}
