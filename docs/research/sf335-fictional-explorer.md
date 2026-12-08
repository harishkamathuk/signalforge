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

The fixture is hardcoded in `signalforge/explorer/fictional.py`, and the
Streamlit entry point deliberately takes **no input paths or filenames**.

## What this proves

One invented five-minute actionable decision at 2025-11-03 10:00 UTC is joined
across four registered OHLC/OLHC × reference/adverse lanes through
`FICTIONAL-5M-20251103T100000Z`. The per-scenario opportunity IDs differ.
Invented one-minute OHLCV is shared by all lanes; volume is *arbitrary units*,
not actual exchange volume. In the reference cases, the candle at 10:02 reaches
both stop and target: the *assumed* OHLC path yields modeled TARGET and the
*assumed* OLHC path yields modeled STOP. The adverse OHLC lane is BLOCKED and
has no trade. The adverse OLHC lane has an unfilled EXPIRED setup and no actual
entry. These outcomes are invented to exercise the UI; they do **not** claim
to reproduce the live strategy evaluator or a prior historical backtest.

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
  for any candle or modeled event outside IS; no OOS data is queried.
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

**Status:** This contract is not a permission and is subject to 04 scientific
mapping, independent review, and a separate 00 owner decision.
