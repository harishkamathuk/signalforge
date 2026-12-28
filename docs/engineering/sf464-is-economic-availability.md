# SF-464 — Permitted IS Economic Metric Availability & Provenance

- **Work item:** [SF-464](https://github.com/harishkamathuk/signalforge/issues/464) (Roadmap [#180](https://github.com/harishkamathuk/signalforge/issues/180); Part 1 Wave 1A — 2nd sequential item after [#455](https://github.com/harishkamathuk/signalforge/issues/455))
- **Authority:** [00 binding CHL disposition](https://github.com/harishkamathuk/signalforge/issues/449#issuecomment-8130506011); standing Trusted LOCAL IS inspection authority [#357#issuecomment-7636000049](https://github.com/harishkamathuk/signalforge/issues/357#issuecomment-7636000049)
- **Verified repository baseline:** `d7179346c2b552ffddcdffe96186d72f1ce4a69d`
- **Conditional Part 1 successor:** [#491](https://github.com/harishkamathuk/signalforge/issues/491) (*NOT authorised for IMP; gated on `00` D-ECON-1 / D-ECON-2 decisions*)
- **Confidentiality:** Strictly sanitised availability metadata only. Zero numeric economic values, private report bytes, study identifiers, private timestamps, or internal paths are recorded here.

---

## 1. Executive Summary

Qualified Trusted LOCAL read-only inspection (`04.38`, `PASS`) of the retained owner-private SF-308 IS disclosure bundle (`schema: sf308-private-owner-is-gross-r-v3`, produced by `scripts/sf308_is_private_disclosure.py`) confirmed:

- Report and receipt SHA-256 byte integrity **PASS**; `IS_ONLY`, `oos: SEALED`, `execution_valid: false`; all four canonical scenario identities **PASS**.
- **Identical availability across all four separate scenario lanes** (`REFERENCE_RAW`/`ADVERSE_RAW` × `BTC_OHLC_PATH_V1`/`BTC_OLHC_PATH_V1`): **14 of 17** catalogued aggregate fields are present per lane in the V3 report, and every mapped `DEFINED`/`UNDEFINED` metric (`average_r_expectancy`, `win_rate`, `profit_factor_r`, `frequency_per_1000_expected_5m_decisions`, `holding_duration_1m_buckets`, plus all four pairwise `assumption_sensitivity` expectancy differences) is **`PRESENT_DEFINED`** across all four lanes.
- **Why Atlas currently displays `Withheld — NOT_APPROVED`:** Current PostgreSQL (`research_models.py`) persists **zero** aggregate IS economics (`NOT_PERSISTED`) and actively blocks per-trade gross modeled `r` at ingest (`research_chart.py:24,43` requires `WITHHELD_R`). Research API (`research_api.py:41`) emits static `WITHHELD / NOT_APPROVED`, and Atlas (`apps/backtest-atlas/src/components/workstation/ConnectedSupportingPages.tsx:13–16`) renders hardcoded static `'Withheld — NOT_APPROVED'` strings — conflating display-policy refusal with persistence and mathematical definition state.

---

## 2. Complete Permitted IS Economic Field Availability Matrix

### 2.1 Per-Trade / Per-Scenario Fields (`ScenarioOutcome` → PostgreSQL → API → Atlas)

| Field | Canonical Saved Result (`scenario_execution.py`) | V3 Private IS Report (`sf308_is_private_disclosure.py`) | PostgreSQL (`research_models.py` / `research_chart.py`) | Research API (`research_api.py` / `projection.py`) | Atlas UI | Authoritative Disposition |
| --- | --- | --- | --- | --- | --- | --- |
| **Modeled lifecycle prices & buckets** (`entry_price`, `exit_price`, `modeled_stop_price`, `modeled_target_price`, `entry_bucket`, `exit_bucket`, `terminal_event_bucket`, `valid_until_boundary`, `strategy_cutoff_boundary`) | `ORIGINAL_SAVED` (`prospective_mapping()`, L446–L462) | Used to derive cohort/aggregates; not exported per trade | Persisted (`research_chart_lanes.lane`) | Exposed (`/v2/.../chart`) | Displayed (chart lines, `ConnectedTimeline`, `ModeledLane`) | **`ORIGINAL_SAVED`** end-to-end |
| **`holding_span_1m_buckets`** | `ORIGINAL_SAVED` (`mapping()`, L474) | Aggregated into `holding_duration_1m_buckets` | Not stored as standalone column | Not exposed as field | Re-derived in UI (`bucketDurationMinutes`) | **`ORIGINAL_SAVED`** → UI-derived |
| **Per-trade gross modeled `r`** | `ORIGINAL_SAVED` (`mapping()`, L474) | Aggregated into IS gross-R totals; not exported per trade | **Blocked at ingest** (`research_chart.py:24,43` enforces `WITHHELD / NOT_APPROVED`) | `WITHHELD / NOT_APPROVED` | `Gross modeled R · WITHHELD / NOT_APPROVED` | **`ORIGINAL_SAVED` → `NOT_PERSISTED` & `NOT_APPROVED`** |

### 2.2 Per-Lane IS Aggregate Cohort, Lifecycle & Gross-R Fields (Identical Across All 4 Canonical Lanes)

| Canonical Field (`sf308_is_economic_report.py:100–124`) | V3 Report Key (`sf308_is_private_disclosure.py:556–604`) | Trusted LOCAL V3 Report Status (4/4 Lanes) | PostgreSQL (`research_models.py`) | Research API (`research_api.py`) | Atlas UI (`ConnectedSupportingPages.tsx`) | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| `created_opportunities_a` | `created_a` | `PRESENT_SCALAR` | `NOT_PERSISTED` (recomputed in `/v1/.../inventory`) | Exposed via `/v1/.../inventory` (`created`) | Displayed in inventory | — |
| `blocked_actionable_signals_b` | `blocked_b` | `PRESENT_SCALAR` | `NOT_PERSISTED` (recomputed in `/v1/.../inventory`) | Exposed via `/v1/.../inventory` (`blocked`) | Displayed in inventory | — |
| `total_actionable_a_plus_b` | `actionable_d` | `PRESENT_SCALAR` | `NOT_PERSISTED` (recomputed in `/v1/.../inventory`) | Exposed via `/v1/.../inventory` (`actionable`) | Displayed in inventory | — |
| `qualified_is_contained_closed_q` | `qualified_is_closed_q` | `PRESENT_SCALAR` | `NOT_PERSISTED` | `NOT_EXPOSED` | Not displayed | Strict IS-contained closed denominator `Q` |
| `excluded_or_censored_x` | `excluded_unresolved_x` | `PRESENT_SCALAR` | `NOT_PERSISTED` | `NOT_EXPOSED` | Not displayed | `X = A - Q` |
| `exclusion_fraction` | *(replaced by `coverage_q_over_a` in V3, L564–L569)* | `ABSENT_FROM_V3_REPORT` | `NOT_PERSISTED` | `NOT_EXPOSED` | Not displayed | Computed in `_is_pair()` (L95–L99); V3 emits complementary `coverage_q_over_a` (`Q / A`) |
| `cutoff_lifecycle` | `cutoff_lifecycle` | `PRESENT_DICT` | `NOT_PERSISTED` | `NOT_EXPOSED` | Not displayed | Keys: `CLOSED`, `EXPIRED`, `REJECTED`, `right_censored_open`, `right_censored_armed` |
| `expected_5m_decisions` | *(verified internally in `_is_pair()`, L42–L46)* | `ABSENT_FROM_V3_REPORT` | `NOT_PERSISTED` | `NOT_EXPOSED` | Not displayed | Checked `observed == expected` before V3 serialization |
| `observed_5m_decisions` | *(verified internally in `_is_pair()`, L42–L46)* | `ABSENT_FROM_V3_REPORT` | `NOT_PERSISTED` | `NOT_EXPOSED` | Not displayed | Checked `observed == expected` before V3 serialization |
| `total_gross_modeled_r` | `gross_modeled_r_total` | `PRESENT_SCALAR` | `NOT_PERSISTED` | `NOT_EXPOSED` (static `WITHHELD`) | Hardcoded `Withheld — NOT_APPROVED` | Gross modeled R only; no fees/funding/slippage |
| `average_r_expectancy` | `gross_modeled_r_mean_per_q` | `PRESENT_DEFINED` | `NOT_PERSISTED` | `NOT_EXPOSED` | Hardcoded `Withheld — NOT_APPROVED` | Mean gross R over `Q` |
| `win_rate` | `win_rate` | `PRESENT_DEFINED` | `NOT_PERSISTED` | `NOT_EXPOSED` | Hardcoded `Withheld — NOT_APPROVED` | — |
| `profit_factor_r` | `profit_factor_r` | `PRESENT_DEFINED` | `NOT_PERSISTED` | `NOT_EXPOSED` | Hardcoded `Withheld — NOT_APPROVED` | Defined in R; `UNDEFINED` when losing R is zero |
| `maximum_cumulative_r_drawdown` | `maximum_cumulative_r_drawdown` | `PRESENT_DICT` | `NOT_PERSISTED` | `NOT_EXPOSED` | Hardcoded `Withheld — NOT_APPROVED` | Strictly cumulative modeled R (**not** equity/monetary drawdown) |
| `frequency_per_1000_expected_5m_decisions` | `frequency_per_1000_expected_5m_decisions` | `PRESENT_DEFINED` | `NOT_PERSISTED` | `NOT_EXPOSED` | Not displayed | — |
| `holding_duration_1m_buckets` | `holding_duration_1m_buckets` | `PRESENT_DEFINED` | `NOT_PERSISTED` | `NOT_EXPOSED` | Not displayed | Min / max / average 1m buckets |
| `modeled_exit_reason_counts` | `modeled_exit_reason_counts` | `PRESENT_DICT` | `NOT_PERSISTED` | `NOT_EXPOSED` | Not displayed | — |
| **Four-set `classification` & 4 pairwise `assumption_sensitivity` expectancy differences** | `classification`, `assumption_sensitivity` (`L617–L633`) | `PRESENT` / 4/4 `PRESENT_DEFINED` | `NOT_PERSISTED` | `NOT_EXPOSED` | Not displayed | Non-pooled per-lane comparisons |

---

## 3. Inspection Limitations & Boundaries

- **Adapted checker qualification:** The original generic v1 checker assumed `four_combinations`; the retained owner-private V3 bundle uses `scenario_sets` (`scripts/sf308_is_private_disclosure.py:556–604`). The adapted read-only LOCAL checker verified report/receipt integrity, `IS_ONLY` / `oos: SEALED` / `execution_valid: false`, four canonical lane identities, and structured field presence; it was not independently code-reviewed, and structured presence (`PRESENT_DICT`/`PRESENT_DEFINED`) does not substitute for exhaustive semantic re-validation.
- **Unverified in LOCAL check:** Per-trade `r` retention inside raw local custody artifacts and live local PostgreSQL/API state were not queried during the LOCAL V3 report check; those layers are established from repository contracts (`scenario_execution.py:474`, `research_chart.py:24,43`, `research_models.py`, `research_api.py:41`).
- **Permanently prohibited:** OOS economics, net-of-cost/funding/slippage PnL, monetary/equity drawdown, cross-lane pooling/averaging, and promotion to `execution_valid = true`.

---

## 4. Recommendations to `00` for Conditional Successor [#491](https://github.com/harishkamathuk/signalforge/issues/491)

1. **D-ECON-2 (Per-lane IS aggregate economics — RECOMMEND APPROVING PART 1 PERSISTENCE & API CONTRACT):**
   - All 14 V3 aggregate metrics + `coverage_q_over_a` + four-set classification + 4 pairwise assumption-sensitivity differences are already `AUTHORISED_DERIVED` and `PRESENT_DEFINED` across all four canonical IS lanes in the owner-private V3 bundle.
   - Recommend authorising **#491** (after Wave 1A `#451` completes) to persist a lean `research_study_economics` table (`PK (study_id, path, profile)` — 4 rows per study, exact decimal strings + explicit `DEFINED`/`UNDEFINED` status, cohort denominators `A`/`Q`/`X`, and gross-of-cost/cumulative-R qualifiers) and expose it through existing `/v1/.../inventory` (zero new per-renewal `/v2` calls per CHL-02), keeping curated Atlas presentation deferred to Part 2.
2. **D-ECON-1 (Per-trade gross modeled `r` — RECOMMEND EXPLICIT OWNER RULING):**
   - Per-trade gross modeled `r` is `ORIGINAL_SAVED` in canonical `ScenarioOutcome` but currently hard-blocked at DB ingest (`research_chart.py:24,43`).
   - Recommend `00` explicitly decide whether `#491` should (a) keep per-trade `r` `WITHHELD / NOT_APPROVED` in `research_chart_lanes` and expose only per-lane IS aggregates, **or** (b) authorise IS-only persistence and `/v2/.../chart` exposure of per-trade gross modeled `r` under strict `SCENARIO_CONDITIONED` / `execution_valid = false` / gross-of-cost qualifiers.
3. **Part 2 Atlas availability wording (deferred):** Once Part 1 is accepted, replace hardcoded `'Withheld — NOT_APPROVED'` strings in `ConnectedSupportingPages.tsx:13–16` with truthful API-driven states distinguishing `AVAILABLE`, `WITHHELD / NOT_APPROVED`, `UNAVAILABLE / NOT_PERSISTED`, and `UNDEFINED`.
