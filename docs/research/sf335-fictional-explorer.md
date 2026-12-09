# SF-335 — Fictional Backtest Explorer (prototype)

**Authority:** issue #335, owner comment #7528972202. This is a fictional-only
interface, *not* historical research evidence or approved historical access.

## Run locally

From the repository root using Python 3.12+:

```bash
python -m pip install -e '.[dev,explorer]'
streamlit run signalforge/explorer/app.py --server.address 127.0.0.1 --server.enableCORS true --server.enableXsrfProtection true --browser.gatherUsageStats false
```

Browse `http://127.0.0.1:8501`. Do not bind `0.0.0.0`, proxy the port,
share the app, add upload controls, or point it at private evidence.

To test:

```bash
python -m pytest -q tests/test_sf335_fictional_explorer.py
```

The deterministic synthetic construction is defined in
`signalforge/explorer/fictional.py` and uses only the committed public
repository fixture plus existing synthetic runner contracts. The Streamlit
entry point deliberately accepts **no input paths or filenames**.

## What this proves

The explorer uses the repository's **existing synthetic-only S01/S02 and
SF-308 F1 causal-blocking cases**, reconstructed in-memory through the
registered scenario runner and the completed-five-minute actionable decision
oracle. There are three selectable fictional cases, and each case shows the
same verified completed-candle decision across four registered OHLC/OLHC ×
REFERENCE_RAW/ADVERSE_RAW scenarios. An independent causal membership check
distinguishes CREATED from BLOCKED without joining unrelated opportunity IDs.

- **S02:** a preceding strategy-owned setup has an observed-format open-gap
  modeled entry at 90,500; reference OHLC models TARGET 92,000 (+1.5R),
  and reference OLHC models STOP 89,500 (-1R).
- **S01:** reference OHLC models the raw-trigger entry at 90,490.4
  then STOP 89,500 (-1R); reference OLHC produces PRE_ENTRY_INVALIDATION
  and EXPIRED with null entry, target, exit and R.
- **F1:** a second synthetic actionable decision is CREATED under reference
  assumptions but BLOCKED by a verified earlier OPEN opportunity under
  adverse assumptions. The blocker ID is retained; no blocked trade exists.

All prices, candle volumes and outcomes are synthetic test evidence, never
historical trading results. Volume is in invented arbitrary units. Scenario
paths are hypothetical ordering assumptions and not observed tick sequences.
The implementation does not introduce a second fill or signal engine.

The chart draws the reported modeled levels and events only. It does **not**
derive event prices from OHLC or invent fills. No indicator snapshot exists:
the UI says unavailable. Decision identity, lane membership and chronology
are validated before rendering. For future protected data, validation MUST be
replaced/extended by the authorised saved-evidence admission, not this fixture
validator.

The fictional display includes no authentic historical data, no original
backtest files, no OOS results, no upload controls, no market-data connector,
no saved-file API, no report export and no network integrations. It is designed
to be served locally on loopback and never starts another process.

## Scientific and access limits

- Candlestick OHLC is an invented observed-format bar; the OHLC/OLHC
  *intraminute path* is hypothetical. Markers are modeled, never real fills.
- The four lane populations must not be pooled or joined by local opportunity
  ID or approximately matching timestamps.
- IS is `[2025-10-31, 2026-07-01) UTC`. The fixture validator fails closed
  for any displayed candle or modeled event outside the allowed synthetic IS
  projection. The registered fictional runner has additional synthetic
  post-split bars to exercise science gates; no authentic OOS data is read,
  and its mixed-window source digest is not exposed in the browser.
- Strict UNKNOWN is not PASS; `execution_valid=false`. No Gate E, PAPER or
  live permission follows from a fictional chart.
- This is not the completed #335 DoD: an authenticated IS one-opportunity
  demonstration requires a separate 00 grant, independent 04 review, and
  reconciliation to genuine saved evidence.

## Proposed authentic-data access contract for owner approval

**Identifier:** `SF335_IS_SINGLE_DECISION_READ_ONLY_V1` — **PROPOSED ONLY**.

Before any access, 04 must resolve the actual persisted field mapping and
provenance of the candle and indicator source, including whether any needed
snapshot exists. A grant should then name:

1. Exactly one authenticated completed-five-minute IS decision ID and
   specific required four-lane cohort/identity mapping, **not** timestamp
   proximity or cross-lane opportunity ID matching.
2. Only the four original immutable lane-specific
   `scenario-result.json`, `actionable-decisions.json`,
   `source-quality.json`, `strict-reference.json`, original receipt,
   parent ACK, detached source-replay attestation, verification-parent ACK,
   and mandatory permit/consumption metadata. Reading must use existing
   original approved hashes and active admission methods.
3. A separately approved, exact original candle source (if accessible within
   its own custody restriction), field-level OHLCV allowlist, volume units,
   and narrowly bounded pre/post signal display window. An example window
   must **not** become an implicit authorisation.
4. Explicit signal, state, modeled event, levels, terminal reason,
   decision-time indicator fields **only if persisted and authenticated**.
   Missing values render unavailable; no recomputation, replay or source
   substitution. Never access original source without independent grant.
5. Trusted-owner local prefiltering before cache/index/chart creation:
   strict IS `[2025-10-31, 2026-07-01) UTC`, no OOS metadata/counts,
   rows or error-derived proxies; reject mixed windows, malformed identity,
   contradictory lifecycle or source-integrity mismatch **without partial UI**.
6. Owner-only 0700 private local files and memory-limited one-decision
   adapter, no full-corpus index, cross-user listener or file-browser. No
   raw private payload in GitHub, tests, CI, logs, exceptions, browser
   telemetry, screenshots or exports. No Tailscale/public service without
   new explicit design and approval.
7. No mutations of original custody, published report, receipts or grants;
   no historical producer/verifier, research rerun, OOS access or G6 retry.
   Reconcile the selected IS decision against independently verified
   saved original evidence and keep all scenario provenance visible.

## COR M07 — one-decision access boundary (proposal only)

The existing original study is persisted in **mixed IS/OOS lane files**, so a
future authenticated adapter may inspect permitted custody metadata only as
explicitly authorised. It MUST reject any output that contains an OOS row,
source URI, filename, count, identifier, timing, metric, exception or derived
proxy. A late UI-side filter is insufficient. The original IS signal decision
uses a completed-five-minute **interval end** (not a minute opening), and
historical candle/chart context must remain strictly within
`[2025-10-31T00:00:00Z, 2026-07-01T00:00:00Z)` except for a separately
specified, reviewed warm-up window. Context is not a free source-access grant.

The proposed `SF335_IS_SINGLE_DECISION_READ_ONLY_V1` request must bind:
the exact owner-approved completed 5m decision end; the authentic
`sf308-actionable-decisions-v1` oracle and source/config identifiers;
four independent scenario result IDs and lane-local opportunity/blocker IDs;
original receipt, parent ACK, source replay attestation and verifier-parent
acknowledgement hashes; original immutable scientific admission identity and
the separately versioned saved-evidence admission contract. Existing
`cross_lane_decision_causes` must verify CREATED/BLOCKED identity and
causal blocking state. A timestamp-nearest join is never admissible.

**Separate candle-source grant required.** 04 must first name the trusted
original candle dataset and verified storage layout, plus byte-addressable
chunks or exact interval partitions that can expose the one selected
decision without reading unrelated or OOS market rows. The default approved
field allowlist is UTC interval start/end, OHLC, volume and explicit
source-quality/unit metadata, but only if each field is authenticated and
scientifically supported. Indicator snapshot fields are excluded unless
independently proven persisted. Authorized context must specify exact
minute counts before and after the completed decision and permitted
inclusive/exclusive boundaries; no implicit entire-run context.

The trusted-owner adapter must fail closed before constructing UI state,
cache, logs, browser response or export when it encounters conflicting
source identities, duplicate decisions, non-causal blocker, malformed
minute gaps, unauthorised context, data exceeding requested limits or
unavailable exact source chunks. Proposed hard maxima for owner review:
**one decision, four lanes, 120 observed-format 1m candles, 50 modeled
events per lane, 5 MiB total decoded payload and 64 MiB process-level
cache budget**. These are suggested limits, not approved science or
permission. No raw source path can be supplied through a browser parameter;
there is no upload mode, query, public listener, Tailscale proxy,
plot export, PNG, JSON download or browser telemetry until separately
approved. The real adapter must be read-only and keep originals and the
G6 aggregate release immutable. Denied paths return fixed non-economic,
non-identifying errors. Fixture tests must mutate fictional OOS candles and
prove byte-identical IS projections, then deny any mixed-window response.

### R04 — explicit split semantics and restricted presentation binding

For fictional tests, the candidate uses a *separate synthetic IS split*
(`START + SPLIT_OFFSET minutes`) to exercise cutoff states. That split is
not an assertion that the real SF-308 IS/OOS cutoff differs from the
approved **2026-07-01 00:00:00 UTC** boundary. A
`VALIDITY_WINDOW_END` expiry exactly at the split remains an EXPIRED
unfilled setup; it must not be rewritten as a right-censored active trade.
When a saved setup remains OPEN or ARMED at split, the presentation must
retain the distinct `IS_CUTOFF_OPEN` / `IS_CUTOFF_ARMED` state with
null, undisclosed terminal economics. The fictional cutoff proof runs
without accessing authentic original evidence.

The local Streamlit application currently displays neither the fictional
mixed-window source hash nor the full-source-dependent actionable-oracle ID,
configuration hash or lane-run identity. Its verification stays in process.
A viewer-visible decision ID is only an approved completed-candle timestamp
namespace; it must not include the full mixed-window oracle hash. If a future
approved authentic adapter needs provenance display, it must issue a new
owner-authorised **IS-only view binding** over individually authenticated
IS records, with a domain-separated digest of the selected rows. Such a
digest never substitutes for internal verification of original mixed-window
source/receipt/attestation identity. No full-input-dependent hashes or
source-derived OOS proxies may appear in the browser, error, telemetry or
export layer.

Tests mutate *fictional-only* post-split candles and require unchanged
permitted IS decisions, four-lane memberships, modeled IS outcomes,
presented candle values and IS view identity. The internal full-source
oracle may legitimately change when a fictional post-split row changes,
but that must not affect the permitted IS projection. Any mixed-window
records must be authenticated and projected **inside a separately
owner-approved trusted boundary** before being supplied to UI code.
The current code implements no such authentic adapter or permission.

**R04 authentication authority boundary:** Original scenario containers can
contain mixed IS/OOS records. A future trusted local process may authenticate
the original mixed-window container bytes, receipt chain, source identity and
mandatory custody evidence **only after a separate explicit Conversation 00
owner decision grants that specific internal access**. That authentication
step is not an application data feed: mixed-window container rows, summaries,
hashes, filenames, counts, identifiers, metadata, exceptions or indirect OOS
proxies are prohibited from all application-facing outputs. The trusted
component must produce only a separately verified, explicitly allowlisted,
bounded IS projection and must fail closed before any browser/cache/log
response if the boundary cannot be proven. This proposed contract is
**not a grant**, and the fictional prototype implements **no** authentic
reader, authenticator, original-file traversal or access escalation.

The R04 fictional test uses a registered OPEN-at-split F1 case: changing only
one fabricated post-split candle must produce a **genuinely different saved
post-split modeled outcome** while the IS decision, pre-split bars, cutoff
status, null terminal economics and display-safe presentation binding remain
identical. No authentic market or historical OOS evidence is involved.

**Authority status:** reserved for a separate 00 owner decision. This
prototype does not implement the authentic adapter or access protected
source/report files.

**Status:** This contract is not a permission and is subject to 04 scientific
mapping, independent review, and a separate 00 owner decision.
