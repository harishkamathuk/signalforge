# SignalForge Backtest Explorer

A desktop-first, fictional research prototype for comparing modeled outcomes across two price paths and two execution profiles. This directory contains the complete frontend.

## Run locally

Use Node.js 20.19+ within 20.x, or 22.12+.

```sh
npm ci
npm run dev
```

Open the local address printed by Vite. The default selection is S02 with Reference execution. Choose a case and execution profile, then select either outcome to inspect its price levels and timeline.

```sh
npm test
npm run lint
npm run build
npm run preview
```

Stage 1 covers comparison, price levels, timeline, and technical details. The chart is scheduled for Stage 2 after visual review. The frontend uses local fictional fixtures. Adverse fill prices and returns that the specification leaves unspecified display as unavailable. Dates represent fictional completed decisions, and the timeline omits event times where minute buckets were not supplied.
