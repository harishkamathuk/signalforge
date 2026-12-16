/** Keep the chart library browser-only; the component owns its asynchronous lifecycle. */
export function loadChartLibrary() {
  return import('lightweight-charts');
}
