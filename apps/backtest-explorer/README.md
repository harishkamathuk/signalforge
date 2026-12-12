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

## Scientific-contract corrections and limits

Every supplied outcome is checked, including earlier causal blockers. The
fictional manifest is bound to the approved BTC baseline configuration.
Canonical lifecycle fields must be present: validity is the five minutes
following the completed decision, entry precedes validity end, unfilled expiry
retains a saved stop, and CLOSED rows carry a target and inclusive holding span.
F1 expires at its following-five-minute boundary; S01's invented event bucket
is placed before that boundary. These bucket placements are illustrative,
not historical event times or a replay of the original fictional candle set.

Target and R checks follow the approved baseline and saved-verifier contract:
target = entry + 1.5 × (entry − stop), and gross R = (exit − entry) /
(entry − stop), under a fresh 28-digit Decimal context. Crossing-only exits
must equal the stop or target base adjusted by the registered profile's exit
slippage. Opening-gap exits need source/trace evidence and are unsupported by
this bounded fixture path. Adverse values receive the same internal validation
before being withheld. Missing values are never calculated into the output.

The chart's candles did **not** generate the transcribed outcomes. Chart OHLC,
volume and date/bucket placement are separately constructed illustrations.
Volume uses invented units; it is neither BTC, contract nor monetary volume.
No historical source, indicator snapshots or intraminute observations are
available. OPEN means a modeled entry exists and no exit has yet occurred;
ARMED means a created setup has not entered. Either state can block another
decision. A BLOCKED decision is not an opportunity or a losing trade.
Comparison explanations are derived from the admitted lane records.

Noninterference evidence is deliberately separated:

- The app adapter denies mixed-window input as a whole. Different rehashed
  fictional post-split STOP/TARGET outcomes produce the same fixed denial.
- The existing `_is_pair` IS-only calculation produces identical canonical
  output for those genuinely different fictional post-split outcomes.
- The existing four-lane fictional disclosure integration test exercises
  complete saved/custody-shaped admission and different post-split outcomes.
  It is research-boundary evidence, not an Atlas historical-projector test.
- No future trusted single-decision projector is implemented or qualified.
  Its authority, authentication and noninterference gates remain prerequisites
  for authentic integration. Opaque-ID independence alone is not that proof.

Operational restrictions: serve only on loopback using the commands above.
Do not override the host to a public/Tailscale interface, upload evidence,
enable telemetry or add exports. Any remote access needs a separate approved
private-access design. Run with fictional inputs only; an installed dependency
or readable file does not grant historical access. Generic server errors use
fixed output rather than raw exception/evidence text.

The dedicated `Backtest Explorer` GitHub workflow executes the saved-byte
adapter suite, frontend suite, TypeScript, lint and production build. Python
research CI alone does not establish execution of these application checks.
The committed app `src/lib` helpers are explicitly exempted from the root
Python `lib/` ignore rule so a clean checkout has its required modules.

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

## Authentic one-decision local mode (not authorised by installation)

The `/` route remains fictional; `/authentic` is unavailable without the
separately approved local service. Read the
[proposed V1 contract](../../docs/engineering/sf335-authentic-adapter-contract-v1.md).
Do not open any original data merely because the software builds.

After reviewed merge, manually sync the exact approved revision. Use a
dedicated isolated WSL Python virtual environment (no system/user site
packages). From the repository root, install/test using synthetic data:

```sh
python -m pip install -e '.[dev,research]'
python -m pytest -q tests/unit/explorer tests/integration/explorer
cd apps/backtest-explorer
bun install --frozen-lockfile
npm test
npm run build
npx tsc --noEmit
npm run lint
SF335_PRODUCTION_E2E=1 npm test -- src/test/authentic-e2e.test.tsx
cd ../..
```

The connected Chromium proof is in CI; it uses only generated synthetic
science. For actual local qualification, ensure the exact clean checkout,
owner-private config and separate original roots. Move any existing
`.output` software build aside manually (no original-file moves).
Prepare the fresh software fingerprint using the dedicated venv:

```sh
python -I -B scripts/sf335_local_explorer.py --config "$SF335_LOCAL_CONFIG" --prepare-runtime
```

This control-only build never opens original sources. Retain its fingerprint
in the private scope as runtime_sha256. With the exact scope and locally
generated secret nonce, prepare the approval-time commitment:

```sh
python -I -B scripts/sf335_local_explorer.py --config "$SF335_LOCAL_CONFIG" --commit-scope
```

Only the nonce-protected scope commitment is publishable. After explicit 00
approval of that exact scope and independent 04 acceptance, supply the new
immutable owner comment URL via SF335_DECISION_URL. Validate control and
actual runtime identity without original reads:

```sh
python -I -B scripts/sf335_local_explorer.py --config "$SF335_LOCAL_CONFIG" \
  --decision-url "$SF335_DECISION_URL" --validate-config
```

The next command **does** open the exact approved original files; use only
inside the separately valid grant. It consumes a nonrestartable scope before
IO. Do not first run --check unless another admission is expressly allowed.

```sh
python -I -B scripts/sf335_local_explorer.py --config "$SF335_LOCAL_CONFIG" \
  --decision-url "$SF335_DECISION_URL"
```

Open http://127.0.0.1:4174/authentic. Compare the selected decision and four
lanes with the admitted saved fields and source candles, check loopback
listeners and denial/expiry, and stop with Ctrl+C. Report only permitted
coarse status. On any denial STOP; do not substitute a file, change
permissions, rerun protected research or silently renew authority.

### Startup progress and owner-local diagnostics

The launcher prints fixed operational stages to stderr, then prints the URL
**only after** the new Node process answers its private instance challenge,
its Python backend responds and `/authentic` serves HTML. This establishes
application readiness, not successful scientific reconciliation or a browser
chart. Readiness never requests the approved evidence view. Chromium proof
uses generated synthetic data through the actual launcher; original authority
and installation identity are substituted only inside the test process.

Each invocation creates a new `sf335-diagnostic-<random>.jsonl` in the existing
private control directory (0600, exclusive creation). No exception text, raw
child stderr, paths, identifiers, hashes, values or credentials are recorded.
Stage wall time, **Python-process CPU** (excluding child CPU), process peak RSS
(KiB on supported Linux), debited original bytes/read attempts and child exit
status remain owner-private: they are source-dependent and must not be copied
to GitHub, Cloud or shared reports. A debit is a budget reservation, not proof
that a read completed. Read counters are retained after evidence/candle stages
and on normal failure, without per-file logging. Diagnostic I/O time is also
measured cumulatively. Already completed records are fsynced; a final START
without completion establishes only the last reached stage, never a timeout.
SIGKILL, hard OOM, power loss or a full disk can prevent a terminal record.

Troubleshoot once, without retrying original admission:

1. Retain the fixed console stage/category and the private diagnostic file.
2. `AUTHORITY_UNAVAILABLE`: check the exact grant/expiry/revocation/network
   locally. `CONFIGURATION_RUNTIME`: investigate software/configuration binding.
3. `ADMISSION_CONSUMED` or `SESSION_UNAVAILABLE`: stop; never remove a marker
   or infer permission to restart. A failed claim can also be a session lock.
4. `ADMISSION_TIMEOUT` identifies an actual admission deadline/alarm;
   `RESOURCE_EXHAUSTED` covers memory/CPU signals or resource setup. Stage wall,
   Python CPU, RSS and budget debits help separate causes; a category alone
   does not establish an invalid historical source.
5. `EVIDENCE_VALIDATION`, `CANDLE_CONTEXT`, `PROJECTION_UNAVAILABLE` identify
   the failing validation family. Do not repair, reselect or print source data.
6. `BACKEND_STARTUP`, `FRONTEND_STARTUP`, `FRONTEND_EXIT` identify service
   problems. Readiness has a bounded ten-second allowance **within** the same
   nonrenewable admission deadline. Check local port 4174 and safe child status;
   raw stderr remains discarded to avoid protected request/response leakage.
7. On `DIAGNOSTICS_UNAVAILABLE` stop and resolve private diagnostic storage.
   Earlier completed records may still be useful. No automated original retry.

For adoption, use the reviewed merged correction in a separately qualified
software checkout/runtime; run the documented synthetic suites and connected
proof there. Do not update the frozen consumed-grant installation in place.
Retain existing offline selection/qualification unchanged. Code-only diagnostic
changes do not themselves invalidate immutable source/custody/candle evidence;
04 must assess any affected assurance, and the changed software/build/runtime
identity requires a new exact scope commitment and owner grant before a genuine
attempt. No offline preparation repetition or new source read is authorised by
installation. The original failure cause remains unknown.

See the [correction scope and decision packet](../../docs/engineering/sf335-admission-diagnostics.md)
for measured synthetic diagnostic overhead, retained qualification reuse and
controls deferred to the proportionality review.

## Standing LOCAL artifact inspection

The preferred ordinary workflow is now the separate
[standing-local inspection V1](../../docs/engineering/sf335-standing-local-inspection-v1.md)
under owner decision #357 / 7636000049. It reuses retained qualification and
publishes the same private IS case once. `scripts/sf335_inspection.py view`
then starts/restarts from that artifact with no original research reads,
remote grants, runtime closure hashing or protected consumption. Legacy commands
above retain their historical contract and must not reuse consumed slots.

Every new command preserves its private session logs under the artifact store,
including redacted Node stdout/stderr and detailed software failures. These
logs survive application shutdown and must stay local; mixed-container failures
retain frames only, never raw exception/payload or OOS values. See the contract
for exact commands, retention, recovery and operational limits.
