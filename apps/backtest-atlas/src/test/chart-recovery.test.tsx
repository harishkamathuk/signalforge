import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ScenarioPriceChart } from '@/components/explorer/ScenarioPriceChart';
import { CASES } from '@/signalforge/data';

type Move = (param: { seriesData: Map<unknown, unknown> }) => void;
const harness = vi.hoisted(() => {
  const makeSeries = vi.fn(() => ({ setData: vi.fn() }));
  const makeChart = () => {
    const series = makeSeries();
    let move: Move | undefined;
    return {
      series,
      addSeries: vi.fn(() => series),
      panes: vi.fn(() => []),
      timeScale: vi.fn(() => ({ fitContent: vi.fn() })),
      resize: vi.fn(),
      applyOptions: vi.fn(),
      remove: vi.fn(),
      subscribeCrosshairMove: vi.fn((callback: Move) => { move = callback; }),
      emit: (param: { seriesData: Map<unknown, unknown> }) => move?.(param),
    };
  };
  const library = {
    createChart: vi.fn(makeChart),
    CandlestickSeries: 'candles', LineSeries: 'line', HistogramSeries: 'volume',
    CrosshairMode: { Normal: 0 }, LineStyle: { Dashed: 2, Solid: 0 },
    createSeriesMarkers: vi.fn(),
  };
  const load = vi.fn(() => Promise.resolve(library));
  return { makeChart, createChart: library.createChart, library, load };
});
vi.mock('@/components/explorer/loadChartLibrary', () => ({
  loadChartLibrary: harness.load,
}));

function requiredFixture(id: string) {
  const found = CASES.find((c) => c.id === id);
  if (!found) throw new Error('Missing authored fixture');
  return found;
}
const fixture = requiredFixture('S02');
const other = requiredFixture('F1');
const primary = fixture.outcomes.REFERENCE.OHLC;
const next = other.outcomes.ADVERSE.OHLC;

const observers: TestObserver[] = [];
class TestObserver {
  observe = vi.fn();
  disconnect = vi.fn();
  constructor(private callback: () => void) { observers.push(this); }
  trigger() { this.callback(); }
}
const frames = new Map<number, FrameRequestCallback>();
let nextFrame = 0;
const originalContext = Object.getOwnPropertyDescriptor(HTMLCanvasElement.prototype, 'getContext');
function fakeCanvas() {
  return { clearRect() {}, fillRect() {}, fillStyle: '', getImageData: () => ({ data: [0, 0, 0, 255] }) };
}
function setCanvas(factory: () => unknown) {
  Object.defineProperty(HTMLCanvasElement.prototype, 'getContext', { configurable: true, writable: true, value: factory });
}
function deferredLibrary() {
  let resolve: ((value: typeof harness.library) => void) | undefined;
  const promise = new Promise<typeof harness.library>((done) => { resolve = done; });
  if (!resolve) throw new Error('Promise not initialized');
  return { promise, resolve };
}
async function settle() {
  await act(async () => { await Promise.resolve(); });
}
function chartAt(index = 0) {
  const result = harness.createChart.mock.results[index];
  if (!result || result.type !== 'return') throw new Error('Chart not created');
  return result.value;
}
function observerAt(index = 0) {
  const observer = observers[index];
  if (!observer) throw new Error('Observer not created');
  return observer;
}
function flushFrames() {
  for (const [id, cb] of frames) { frames.delete(id); cb(0); }
}
async function retry() {
  fireEvent.click(screen.getByRole('button', { name: 'Retry chart' }));
  await settle();
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
}
function show() { return render(<ScenarioPriceChart fcase={fixture} outcome={primary} />); }

beforeEach(() => {
  harness.createChart.mockReset().mockImplementation(harness.makeChart);
  harness.load.mockReset().mockImplementation(() => Promise.resolve(harness.library));
  observers.length = 0;
  frames.clear();
  nextFrame = 0;
  setCanvas(fakeCanvas);
  vi.stubGlobal('ResizeObserver', TestObserver);
  vi.stubGlobal('requestAnimationFrame', (cb: FrameRequestCallback) => { const id = ++nextFrame; frames.set(id, cb); return id; });
  vi.stubGlobal('cancelAnimationFrame', (id: number) => { frames.delete(id); });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  if (originalContext) Object.defineProperty(HTMLCanvasElement.prototype, 'getContext', originalContext);
});

describe('chart fault recovery at the library boundary', () => {
  it('reports failure before creation and retries the current scenario', async () => {
    setCanvas(() => null);
    const view = show();
    await settle();
    expect(screen.getByRole('alert')).toHaveTextContent('Chart could not load.');
    expect(harness.createChart).not.toHaveBeenCalled();
    setCanvas(fakeCanvas);
    await retry();
    expect(harness.createChart).toHaveBeenCalledTimes(1);
    view.unmount();
    expect(chartAt().remove).toHaveBeenCalledTimes(1);
  });
  it('cleans up a partially created chart and retries after population fails', async () => {
    const broken = harness.makeChart();
    broken.addSeries.mockImplementationOnce(() => { throw new Error('injected population failure'); });
    harness.createChart.mockReturnValueOnce(broken);
    const view = show();
    await settle();
    expect(screen.getByRole('alert')).toHaveTextContent('Chart could not load.');
    expect(broken.remove).toHaveBeenCalledTimes(1);
    expect(observerAt().disconnect).toHaveBeenCalledTimes(1);
    await retry();
    expect(harness.createChart).toHaveBeenCalledTimes(2);
    view.unmount();
    expect(chartAt(1).remove).toHaveBeenCalledTimes(1);
    expect(broken.remove).toHaveBeenCalledTimes(1);
  });
  it('contains a resize exception, releases resources and retries', async () => {
    const view = show();
    await settle();
    const chart = chartAt();
    chart.resize.mockImplementationOnce(() => { throw new Error('injected resize failure'); });
    observerAt().trigger();
    expect(() => act(flushFrames)).not.toThrow();
    expect(screen.getByRole('alert')).toHaveTextContent('Chart could not load.');
    expect(chart.remove).toHaveBeenCalledTimes(1);
    expect(observerAt().disconnect).toHaveBeenCalledTimes(1);
    expect(frames.size).toBe(0);
    await retry();
    view.unmount();
    expect(chartAt(1).remove).toHaveBeenCalledTimes(1);
  });
  it('contains a crosshair option exception and retries', async () => {
    const view = show();
    await settle();
    const chart = chartAt();
    chart.applyOptions.mockImplementationOnce(() => { throw new Error('injected crosshair failure'); });
    expect(() => fireEvent.click(screen.getByRole('button', { name: 'Toggle crosshair' }))).not.toThrow();
    expect(screen.getByRole('alert')).toHaveTextContent('Chart could not load.');
    expect(chart.remove).toHaveBeenCalledTimes(1);
    expect(observerAt().disconnect).toHaveBeenCalledTimes(1);
    await retry();
    view.unmount();
    expect(chartAt(1).remove).toHaveBeenCalledTimes(1);
  });
  it('cancels pending initialization when selection changes', async () => {
    const pending = deferredLibrary();
    harness.load.mockReturnValueOnce(pending.promise);
    const view = show();
    expect(harness.load).toHaveBeenCalledTimes(1);
    expect(harness.createChart).not.toHaveBeenCalled();
    view.rerender(<ScenarioPriceChart fcase={other} outcome={next} />);
    expect(harness.load).toHaveBeenCalledTimes(2);
    await settle();
    expect(harness.createChart).toHaveBeenCalledTimes(1);
    await act(async () => { pending.resolve(harness.library); await pending.promise; });
    expect(harness.createChart).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(chartAt().series.setData).toHaveBeenCalledWith(expect.arrayContaining([expect.objectContaining({ time: other.candles[0]?.time, open: other.candles[0]?.open })]));
    view.unmount();
    expect(chartAt().remove).toHaveBeenCalledTimes(1);
  });
  it('cancels queued resize and ignores stale crosshair/observer callbacks after selection change', async () => {
    const view = show();
    await settle();
    const old = chartAt();
    const oldObserver = observerAt();
    oldObserver.trigger();
    expect(frames.size).toBe(1);
    view.rerender(<ScenarioPriceChart fcase={other} outcome={next} />);
    await settle();
    expect(old.remove).toHaveBeenCalledTimes(1);
    expect(oldObserver.disconnect).toHaveBeenCalledTimes(1);
    expect(frames.size).toBe(0);
    act(() => {
      oldObserver.trigger();
      old.emit({ seriesData: new Map([[old.series, { open: 123, high: 124, low: 122, close: 123 }]]) });
      flushFrames();
    });
    expect(old.resize).not.toHaveBeenCalled();
    expect(screen.queryByText(/O 123/)).not.toBeInTheDocument();
    expect(screen.getByText('Fictional OHLCV · UTC · volume in BTC')).toBeInTheDocument();
    view.unmount();
    expect(chartAt(1).remove).toHaveBeenCalledTimes(1);
    expect(frames.size).toBe(0);
  });
  it('cancels pending initialization on unmount', async () => {
    const pending = deferredLibrary();
    harness.load.mockReturnValueOnce(pending.promise);
    const view = show();
    expect(harness.load).toHaveBeenCalledTimes(1);
    view.unmount();
    await act(async () => { pending.resolve(harness.library); await pending.promise; });
    expect(harness.createChart).not.toHaveBeenCalled();
    expect(frames.size).toBe(0);
  });
});
