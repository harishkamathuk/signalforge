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

## Bounded extraction harness (fictional only)

`evidence/extract_fixture.py:extract_fictional_window` accepts four in-memory
`FictionalPacket` bundles, independently retained fixture record pins, one exact
decision end and a separate canonical candle window. It reuses the existing
custody receipt/ACK builders, component hashes and attestation checker, then
`project_fictional_decision` and the existing cross-lane causal checker. It
returns two JSON-compatible allowlists: `decision` (the existing fictional v2
presentation) and `candles`. No input documents are modified or copied to a
browser. Unknown fields and opaque identifiers are never forwarded.

This is a post-admission integration **harness**, not a historical reader or a
replacement for `read_committed_set`. Caller-supplied fixture pins and modeled
attestations prove consistency only. Source-quality and strict-reference
companions are bound by their bytes but are not scientifically qualified by
this harness. The fixtures deliberately label those companions unqualified.
Physical custody, authentic owner authority, consumed permits and original
scientific admission still need the trusted local integration described above.
Authentic worker source-kind records are rejected before scenario decoding.

The separate candle schema is `signalforge-explorer-fictional-candles-v1`:
`source_dataset_id`, `source_content_hash`, `price_basis`, `volume_unit`, and
`bars[]` containing `bucket_start`, `open`, `high`, `low`, `close`, `volume`,
`quality`. Source bindings must match the saved oracle; output drops them.
Only `ILLUSTRATIVE` prices and `FICTIONAL_UNITS` are accepted. UTC minute starts
must be unique, ordered and contiguous in the exact half-open context window,
with positive finite consistent OHLC, nonnegative integer volume and VALID
quality. Every known projected event must fit. The 120-row ceiling is a fixture
budget, not historical context approval. Missing or contradictory data withholds
the entire result. No candles, indicators, fills or R are reconstructed.

The harness does not alter the app's static fixtures, TypeScript admission,
adverse-value withholding or chart input. Its candle document needs an explicit
frontend conversion/admission stage before a future app can load it. No SQLite,
upload endpoint, arbitrary-path endpoint or evidence-serving mode is added.
See [the extraction field and validation map](evidence/EXTRACTION.md).
