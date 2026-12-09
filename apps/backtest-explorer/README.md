# SignalForge Backtest Explorer

The chart-enabled Atlas application imported from
[The-Data-Wizards/signalforge-backtest-atlas](https://github.com/The-Data-Wizards/signalforge-backtest-atlas)
at upstream revision `2edbeec`, including the six UX refinements from local
Atlas commit `560721c`. The Streamlit and Stage 1 GUI PRs are superseded.

## Run locally

Use Node.js 22.12+ and Bun to install the locked dependencies.

```sh
bun install --frozen-lockfile
npm run dev
```

Open the loopback URL printed by Vite. S02 opens on Reference, with both path
outcomes alongside the selected-scenario chart. S01 shows pre-entry
invalidation and F1 shows the difference between expiry and causal blocking.

```sh
npm test
npm run lint
npm run build
HOST=127.0.0.1 PORT=4174 node .output/server/index.mjs
```

With Python 3.12+ and the repository package installed, run
`python -m pytest -q evidence` from this directory. Regenerate the committed
fictional presentation fixture with:

```sh
python evidence/synthetic_fixture.py > src/signalforge/saved-projections.json
```

## Fictional presentation v2

The read-only Python adapter consumes bounded, canonical fictional
`scenario-result-v2` and `sf308-actionable-decisions-v1` envelopes.
It checks the registered path and profile, source/configuration identity, run
and result identity, and the common completed five-minute decision. It reuses
`cross_lane_decision_causes` to distinguish creation from blocking by an
earlier lane-local opportunity. Browser data is a strict allowlist validated
again at TypeScript runtime. Admission failure withholds the view.

| Saved fixture field | Presentation |
| --- | --- |
| Oracle actionable interval and result signal interval | Fixture case key and common completed five-minute decision end |
| Saved path and fill assumptions | Four entries keyed by the registered profile and path identifiers |
| Outcome state and reason or blocked row | CREATED/BLOCKED membership, terminal state and reason, and verified earlier OPEN/ARMED state for a blocked row |
| Selected CLOSED entry, stop, target, exit and gross modeled R | Decimal strings for Reference. Adverse classifications and minute buckets are retained, with economics explicitly withheld. The Python adapter still requires and checks the saved values. |
| Modeled entry, exit and terminal buckets | Known times at UTC minute precision. A lifecycle label with unknown timing gets no inferred bucket. |
| Unsaved raw trigger, independent signal stop, exact trace, indicators and original volume provenance | Unavailable. Chart candles and volume are a separate illustrative fixture. |
| Source and configuration IDs, hashes, blocker opportunity ID | Excluded from the presentation. Explicit fictional provenance, scenario-conditioned certainty and `execution_valid=false` identify the evidence tier. |

The ambiguity economics are transcribed from the existing authorized fictional
fixtures verified at [PR #336's recorded revision](https://github.com/harishkamathuk/signalforge/tree/59199ed465163d5efcf8ecc5d0ca915a8d16f993).
Atlas assigns illustrative fixture dates and buckets for its local scenarios.
It does not infer fills, event ordering, blockers or numeric overlays from the
candles, execute the strategy, or verify historical custody. An adverse
known bucket with withheld economics has no price-positioned fill marker.

The fixture tests exercise all 12 lanes, compare deterministic generated
bytes and the committed projection, and challenge malformed or crossed
identities, original lineage, economics, chronology, blocker attribution,
trace and OOS bounds. Changing an opaque fictional source hash consistently
across canonical inputs leaves the presentation unchanged. Inputs with rows
outside the allowed window are withheld, not filtered. This bounded fixture
path withholds nonempty traces and unsupported terminal states, including
cutoff-censored OPEN/ARMED rows.

## Historical WSL acceptance

This branch has no historical file reader. A separately approved
one-opportunity access contract is required for operator-local WSL admission.
The trusted local step must reconcile the four saved lanes with the approved
receipt, parent acknowledgement and applicable source-replay and verifier
attestations. It must supply only an allowlisted in-sample projection and
separately admitted candle data to Atlas. See
[SF-335](https://github.com/harishkamathuk/signalforge/issues/335).
