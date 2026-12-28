# SF-455 — Historical SF-308 Indicator Evidence Availability

- **Story:** [SF-455](https://github.com/harishkamathuk/signalforge/issues/455) (Parent Feature [#449](https://github.com/harishkamathuk/signalforge/issues/449); Part 1 Wave 1A)
- **Authority:** [00 binding CHL disposition](https://github.com/harishkamathuk/signalforge/issues/449#issuecomment-8130506011)
- **Verified repository baseline:** `57791fd8d9a710b4749683037f6159645e7d372f`
- **Scope:** Read-only source-serializer availability disposition for original SF-308 BTC Momentum historical charts. Zero schema changes, zero production Atlas GUI changes, zero historical replay or backfill, and zero OOS access.

---

## 1. Executive Disposition

Original SF-308 BTC Momentum (`btc_momentum_baseline_v0`, `0.1.0-experimental`) canonical artifacts retain **zero numeric strategy indicator values** (no EMA(9), EMA(20), EMA(50), RSI(14), ADX(14), or MACD(12,26,9)) and **zero decision rule operands or rejection reasons**.

Their unavailable display in Research API and Backtest Atlas (`UNAVAILABLE / NOT_PERSISTED`) reflects that numeric indicator observations were **`NOT_RECORDED`** by the original canonical serializers. Absence of persisted indicator readings establishes only that those fields were not recorded; absence alone does not diagnose whether strategy evaluation succeeded or failed.

---

## 2. Source-to-Atlas Availability Matrix

| Evidence Field | Original SF-308 Producer (`scenario_execution.py` / `btc_momentum_baseline_v0.py`) | Canonical Result / Oracle Artifact | PostgreSQL (`research_models.py`) | Research API (`projection.py` / `research_api.py`) | Atlas UI (`ConnectedChart.tsx`) | Authoritative Disposition |
| --- | --- | --- | --- | --- | --- | --- |
| **EMA(9), EMA(20), EMA(50)** (5m completed candles) | Computed transiently in `IndicatorEngine.update()` | Not serialized | `NOT_PERSISTED` (`research_charts.decision.indicators`) | `UNAVAILABLE / NOT_PERSISTED` | `UNAVAILABLE / NOT_PERSISTED` | **`NOT_RECORDED`** |
| **RSI(14), ADX(14)** (5m completed candles) | Computed transiently in `IndicatorEngine.update()` | Not serialized | `NOT_PERSISTED` | `UNAVAILABLE / NOT_PERSISTED` | `UNAVAILABLE / NOT_PERSISTED` | **`NOT_RECORDED`** |
| **MACD(12,26,9)** (`line`, `signal`, `histogram` — diagnostic only; plus `macd_signal_positive` boolean) | Appended to `BtcMomentumBaselineDecision.reasons` (actionable bars only) and `macd_signal_positive: bool \| None` on decision object; discarded in `ScenarioResearchRunner.run()` | Not serialized | `NOT_PERSISTED` | `UNAVAILABLE / NOT_PERSISTED` | `UNAVAILABLE / NOT_PERSISTED` | **`NOT_RECORDED`** |
| **Decision rule operands & rejection reasons** (`trend_not_met`, `setup_not_met`, `rsi_not_met`, `adx_not_met`, warmup) | Produced transiently in `BtcMomentumBaselineDecision.reasons`; discarded in runner | Not serialized | `NOT_PERSISTED` | `UNAVAILABLE / NOT_PERSISTED` | `UNAVAILABLE / NOT_PERSISTED` | **`NOT_RECORDED`** |
| **Signal interval `[S, T)`** (`signal_interval_start`, `signal_interval_end`) | Produced | `ORIGINAL_SAVED` in v2 `ScenarioOutcome.prospective_mapping()` (excluded from legacy v1 `ScenarioOutcome.mapping()`) and `ScenarioBlockedDecision.mapping()` | Persisted (`research_decisions`, `research_charts.decision`) | Exposed (`/v1/.../decisions`, `/v2/.../chart`) | Displayed (5m Strategy & 1m Execution) | **`ORIGINAL_SAVED`** |
| **`raw_trigger`, `signal_stop`** (decision-level signal fields) | Produced via `strategy.arm_intent()` into `ArmedSetupView` | `modeled_stop_price` saved in v2 `ScenarioOutcome.prospective_mapping()` (excluded from legacy v1 `mapping()`); `raw_trigger` not serialized in outcome | Lane `modeled_stop_price` persisted; `research_charts.decision.raw_trigger` & `signal_stop` = `NOT_PERSISTED` | Lane `modeled_stop_price` exposed; `decision.raw_trigger` & `signal_stop` = `UNAVAILABLE / NOT_PERSISTED` | Lane stop shown; decision-level trigger/stop shown as `UNAVAILABLE / NOT_PERSISTED` | **`NOT_PERSISTED`** (decision level) |
| **Intraminute `ScenarioTrace`** (`ordering`: `ASSUMED` / `OBSERVED_OPEN`; `action` includes `ASSUMED_SEGMENT`) | Produced | `ORIGINAL_SAVED` (`ScenarioResearchResult.trace`) | Not persisted as trace rows (`research_charts.decision.exact_trace` stores unavailable marker) | Authentic producer (`projection.py:116`) assigns `UNAVAILABLE / UNSUPPORTED` (schema permits `NOT_PERSISTED` or `UNSUPPORTED`) | `UNAVAILABLE / UNSUPPORTED` (authentic) or `UNAVAILABLE / NOT_PERSISTED` (fictional fixture) | **`ORIGINAL_SAVED` → `UNAVAILABLE / UNSUPPORTED`** (authentic wire) |
| **Admitted 1m OHLCV candles** (`T - 5m .. terminal`) | Original 1m source bars | Source-bound | Persisted (`research_chart_candles`) | Exposed (`/v2/.../chart`) | Displayed (1m Execution & derived 5m Strategy) | **`ORIGINAL_SAVED`** *(pre-signal `< T - 5m` tracked in [#486](https://github.com/harishkamathuk/signalforge/issues/486))* |

---

## 3. Verified Repository Evidence

1. **Strategy evaluation (`signalforge/runtime/btc_momentum_baseline_v0.py`, L82–L143):**
   `BtcMomentumBaselineV0Strategy.evaluate_completed_candle()` reads `ema9`, `ema20`, `ema50`, `rsi14`, `adx14`, and `macd_line`/`macd_signal`/`macd_histogram` from `IndicatorSnapshot`. It records `macd_signal_positive: bool | None` on `BtcMomentumBaselineDecision` (L142) and appends `macd_line`, `macd_signal`, and `macd_histogram` strings to `decision.reasons` on actionable bars only (L128–L132); EMA, RSI, and ADX numeric values are never placed on the decision object.
2. **Scenario runner & canonical serializers (`signalforge/research/scenario_execution.py`, L412–L495, L849–L870, L1117–L1145):**
   - `ScenarioResearchRunner.run()` calls `snapshot = engine.update(completed_candle)`, evaluates `strategy.evaluate_completed_candle(...)`, and passes `decision` into `_arm()` (L849–L870). `_arm()` delegates to `strategy.arm_intent(candle, decision)` and `strategy.armed_policy(signal, view)`; in `BtcMomentumBaselineV0Strategy.arm_intent()` (`btc_momentum_baseline_v0.py:145–152`), only `decision.actionable`, `candle.close`, and `candle.low` are consumed.
   - Neither `snapshot`, `decision.reasons`, nor `decision.macd_signal_positive` is retained in `ScenarioOutcome.mapping()` (legacy v1, L464–L476), `ScenarioOutcome.prospective_mapping()` (v2 reporting evidence adding `signal_interval_start/end`, `valid_until_boundary`, `strategy_cutoff_boundary`, `terminal_event_bucket`, `attempted_entry_bucket`, `modeled_stop_price`, `modeled_target_price`, L446–L462), `ScenarioBlockedDecision.mapping()` (L480–L495), or `ScenarioTrace.mapping()` (L412–L427, where `ordering` is `"ASSUMED"` or `"OBSERVED_OPEN"` and `action` records `"ASSUMED_SEGMENT"` at L842).
3. **Decision oracle (`signalforge/research/sf308_science_v2.py`, L140–L163):**
   `_actionable_decision_oracle_core()` serializes run/source/strategy provenance metadata (`schema_version`, `science_contract`, `source_dataset_id`, `source_content_hash`, `source_diagnostic_id`, `strategy_id`, `strategy_version`, `strategy_config_hash`, `engine_calculation_version`, `repository_revision`, IS window bounds) alongside `visited_5m_decision_ends` and `actionable_5m_decision_ends` timestamps. Its decision-evidence payload contains zero indicator values or rule operands.
4. **Schema vs. producer unavailable contract & existing regression coverage:**
   - **Schema permission:** Both `signalforge/explorer/contracts.py` (`Unavailable`, L61; `Decision`, L115–L124) and `apps/backtest-atlas/src/research/chart-contract.ts` (`unavailable`, L23; `viewSchema.decision`, L41–L45) type `raw_trigger`, `signal_stop`, `indicators`, and `exact_trace` as `Unavailable`, permitting **either** `NOT_PERSISTED` or `UNSUPPORTED`.
   - **Actual authentic producer assignment (`signalforge/explorer/projection.py`, L112–L118):** `decision_fields()` explicitly assigns `{"status": "UNAVAILABLE", "reason_code": "NOT_PERSISTED"}` to `raw_trigger`, `signal_stop`, and `indicators`, and `{"status": "UNAVAILABLE", "reason_code": "UNSUPPORTED"}` to `exact_trace`.
   - **Existing regression coverage (AC3):** `tests/fixtures/sf367/chart-v1.json` (L15–L29) populates all four `decision` unavailable fields as `UNAVAILABLE / NOT_PERSISTED`; `tests/integration/persistence/test_sf367_chart.py` (L137–L151) asserts whole-view round-trip equality of that fixture through PostgreSQL and `/v2/.../chart` (note: line 143 checks whole-chart absence, not an individual indicator field). On the Atlas side, `apps/backtest-atlas/src/test/chart-contract.test.ts`, `connected-workstation.test.tsx`, and `tests/browser/chart.spec.mjs` validate schema decoding and rendering of the unavailable `Signal field availability` fields without expanding production GUI behaviour in Part 1.

> **Scope qualification (`UNVERIFIED` non-canonical logs):** Repository source inspection establishes absence from every canonical SF-308 serializer and database projection. Whether any separate, non-canonical local diagnostic log outside the canonical serializer retained transient `decision.reasons` strings is `UNVERIFIED` from repository inspection alone; no such non-canonical file is admissible as authoritative research evidence.

---

## 4. Non-Backfill Policy & Successor Boundaries

- **No historical backfill under SF-455:** Original SF-308 artifacts remain unmodified and permanently classified `NOT_RECORDED` for numeric indicator values.
- **Future backtests (Part 1 Foundation):** Native indicator and decision-rationale capture for future studies is governed by [#451](https://github.com/harishkamathuk/signalforge/issues/451) (canonical contract reusing `domain/indicators.py` and `StrategyDecisionFact`), [#452](https://github.com/harishkamathuk/signalforge/issues/452) (full continuous eligible qualified IS PostgreSQL retention), and [#453](https://github.com/harishkamathuk/signalforge/issues/453) (Research API readback), with Atlas visualisation deferred to Part 2 ([#489](https://github.com/harishkamathuk/signalforge/issues/489), [#454](https://github.com/harishkamathuk/signalforge/issues/454)).
- **Gated historical reconstruction candidate ([#490](https://github.com/harishkamathuk/signalforge/issues/490)):** Any future IS-only **`RECONSTRUCTED_DERIVED`** indicator projection for SF-308 is strictly gated on `#451`/`#452`, an explicit `02` scientific assessment establishing numerical equivalence beyond actionable partition agreement alone, and separate `00` execution authority. Reconstructed rows may never be labelled `ORIGINAL_SAVED` or `ORIGINAL_CAPTURED`.
- **Standing restrictions preserved ([`#449#issuecomment-8130506011`](https://github.com/harishkamathuk/signalforge/issues/449#issuecomment-8130506011)):** G6 consumed, OOS SEALED, `UNKNOWN != PASS`, T09b `UNPROVEN_NOT_PASS`, `execution_valid = false`, and modeled R WITHHELD remain binding; no new historical execution, reconstruction, schema/API/GUI changes, PAPER/live activity, or external release are authorised here.
