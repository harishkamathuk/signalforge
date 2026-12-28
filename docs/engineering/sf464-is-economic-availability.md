# SF-464 — Permitted IS Economic Metric Availability & Provenance

- **Work item:** [SF-464](https://github.com/harishkamathuk/signalforge/issues/464) (Roadmap [#180](https://github.com/harishkamathuk/signalforge/issues/180); Part 1 Wave 1A — 2nd sequential item after [#455](https://github.com/harishkamathuk/signalforge/issues/455))
- **Authority:** [00 binding CHL disposition](https://github.com/harishkamathuk/signalforge/issues/449#issuecomment-8130506011); standing Trusted LOCAL IS inspection authority [#357#issuecomment-7636000049](https://github.com/harishkamathuk/signalforge/issues/357#issuecomment-7636000049)
- **Verified repository baseline:** `d7179346c2b552ffddcdffe96186d72f1ce4a69d`
- **Conditional Part 1 successor:** [#491](https://github.com/harishkamathuk/signalforge/issues/491) (*NOT authorised for IMP; gated on `00` D-ECON-1 / D-ECON-2 decisions*)
- **Confidentiality:** Strictly sanitised availability metadata only. Zero numeric economic values, private report bytes, study identifiers, private timestamps, or internal paths are recorded here.

---

## 1. Executive Summary (Observed LOCAL Evidence vs. Repository Contracts)

Qualified Trusted LOCAL read-only inspection (`04.38`, `PASS` with recorded limitations below) of the retained owner-private SF-308 IS disclosure bundle (`schema: sf308-private-owner-is-gross-r-v3`, produced by `scripts/sf308_is_private_disclosure.py`) established:

- **Observed LOCAL bundle integrity & scope:** Report/receipt SHA-256 byte integrity **PASS**; `IS_ONLY`, `oos: SEALED`, `execution_valid: false`; all four canonical scenario identities **PASS**.
- **Observed LOCAL per-lane availability (identical across all 4 canonical lanes):** **14 of 17** requested aggregate fields are present per lane in the V3 report:
  - **6 `PRESENT_SCALAR`:** `created_opportunities_a`, `blocked_actionable_signals_b`, `total_actionable_a_plus_b`, `qualified_is_contained_closed_q`, `excluded_or_censored_x`, `total_gross_modeled_r` (scalar presence observed; not wrapped in a `status: DEFINED` object).
  - **5 `PRESENT_DEFINED`:** `average_r_expectancy`, `win_rate`, `profit_factor_r`, `frequency_per_1000_expected_5m_decisions`, `holding_duration_1m_buckets`.
  - **3 `PRESENT_DICT`:** `cutoff_lifecycle`, `maximum_cumulative_r_drawdown`, `modeled_exit_reason_counts` (dictionary presence observed; nested key-level definition inside those dictionaries was not expanded by the LOCAL check).
  - **3 `ABSENT_FROM_V3_REPORT`:** `exclusion_fraction`, `expected_5m_decisions`, `observed_5m_decisions`.
- **Observed LOCAL report-level availability (distinct from per-lane rows):** Four-set `classification` is `PRESENT`; all four pairwise `assumption_sensitivity` expectancy differences are `PRESENT_DEFINED`.
- **Unverified in LOCAL check (repository-contract expectations only):** `coverage_q_over_a` (emitted by `scripts/sf308_is_private_disclosure.py:564–569`, not queried in the 17-field LOCAL check), per-trade `r` inside raw local custody artifacts, and live local PostgreSQL/API state are explicitly marked **`UNVERIFIED`** below.
- **Current Atlas display policy:** Atlas (`apps/backtest-atlas/src/components/workstation/ConnectedSupportingPages.tsx:13–16`) displays static `'Withheld — NOT_APPROVED'` for aggregate metrics. This is a **truthful display-policy statement** (aggregate economics are currently unapproved for Atlas disclosure); it is not evidence that values are absent or mathematically undefined, though it does not independently surface persistence or definition state.

---

## 2. Complete Permitted IS Economic Field Availability Matrix

### 2.1 Per-Trade / Per-Scenario Fields (Repository Contracts; Live Local Custody & DB/API State `UNVERIFIED`)

| Field | Canonical Serializer Contract (`scenario_execution.py`) | Live Local Custody Check | PostgreSQL Contract (`research_models.py` / `research_chart.py`) | Live Local DB / API Check | Research API & Atlas Contract | Authoritative Disposition |
| --- | --- | --- | --- | --- | --- | --- |
| **Modeled lifecycle prices & buckets** (`entry_price`, `exit_price`, `modeled_stop_price`, `modeled_target_price`, `entry_bucket`, `exit_bucket`, `terminal_event_bucket`, `valid_until_boundary`, `strategy_cutoff_boundary`) | `ORIGINAL_SAVED` (`prospective_mapping()`, L446–L462), subject to lifecycle applicability (`BLOCKED` has no fill fields; `EXPIRED` has `NOT_APPLICABLE / NO_FILL` for fill/target/exit prices) | `UNVERIFIED` (not queried in LOCAL check) | Persisted in `research_chart_lanes.lane` only for supported, persisted decisions | `UNVERIFIED` | Exposed via `/v2/.../chart` and displayed in Atlas where persisted and applicable | **`ORIGINAL_SAVED`** (contract-supported; qualified by applicability & coverage) |
| **`holding_span_1m_buckets`** | `ORIGINAL_SAVED` (`mapping()`, L474) for closed trades | `UNVERIFIED` | Not stored as standalone column | `UNVERIFIED` | Not exposed as field; re-derived in Atlas UI (`bucketDurationMinutes`) from entry/exit buckets where closed | **`ORIGINAL_SAVED`** (contract) → UI-derived where applicable |
| **Per-trade gross modeled `r`** | `ORIGINAL_SAVED` (`mapping()`, L474) for closed trades | `UNVERIFIED` | **Blocked at ingest** (`research_chart.py:24,43` enforces `WITHHELD / NOT_APPROVED`) | `UNVERIFIED` | `WITHHELD / NOT_APPROVED` in API & Atlas | **`ORIGINAL_SAVED` (contract) → `NOT_PERSISTED` & `NOT_APPROVED`** |

### 2.2 Per-Lane IS Aggregate Fields (Observed LOCAL V3 Status Across All 4 Canonical Lanes vs. Repo Contracts)

| Canonical Field (`sf308_is_economic_report.py:100–124`) | V3 Report Key (`sf308_is_private_disclosure.py:556–604`) | Observed Trusted LOCAL V3 Status (4/4 Lanes) | PostgreSQL Contract (`research_models.py`) | Live Local DB / API Check | Research API & Atlas Contract | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| `created_opportunities_a` | `created_a` | `PRESENT_SCALAR` | `NOT_PERSISTED` (recomputed from `research_outcomes` in `/v1/.../inventory`) | `UNVERIFIED` | Exposed in `/v1/.../inventory` (`created`) & Atlas inventory | Scalar presence observed |
| `blocked_actionable_signals_b` | `blocked_b` | `PRESENT_SCALAR` | `NOT_PERSISTED` (recomputed in `/v1/.../inventory`) | `UNVERIFIED` | Exposed in `/v1/.../inventory` (`blocked`) & Atlas inventory | Scalar presence observed |
| `total_actionable_a_plus_b` | `actionable_d` | `PRESENT_SCALAR` | `NOT_PERSISTED` (recomputed in `/v1/.../inventory`) | `UNVERIFIED` | Exposed in `/v1/.../inventory` (`actionable`) & Atlas inventory | Scalar presence observed |
| `qualified_is_contained_closed_q` | `qualified_is_closed_q` | `PRESENT_SCALAR` | `NOT_PERSISTED` | `UNVERIFIED` | `NOT_EXPOSED` | Strict IS-contained closed denominator `Q` |
| `excluded_or_censored_x` | `excluded_unresolved_x` | `PRESENT_SCALAR` | `NOT_PERSISTED` | `UNVERIFIED` | `NOT_EXPOSED` | `X = A - Q` |
| `exclusion_fraction` | *(not emitted in V3; producer emits `coverage_q_over_a` at L564–L569)* | `ABSENT_FROM_V3_REPORT` (`coverage_q_over_a`: `UNVERIFIED` in LOCAL check) | `NOT_PERSISTED` | `UNVERIFIED` | `NOT_EXPOSED` | Computed in `_is_pair()` (L95–L99); absent from V3 JSON |
| `cutoff_lifecycle` | `cutoff_lifecycle` | `PRESENT_DICT` *(nested keys not expanded in LOCAL check)* | `NOT_PERSISTED` | `UNVERIFIED` | `NOT_EXPOSED` | Source schema keys: `CLOSED`, `EXPIRED`, `REJECTED`, `right_censored_open`, `right_censored_armed` |
| `expected_5m_decisions` | *(verified internally in `_is_pair()`, L42–L46)* | `ABSENT_FROM_V3_REPORT` | `NOT_PERSISTED` | `UNVERIFIED` | `NOT_EXPOSED` | Checked `observed == expected` before V3 projection; absent from V3 JSON |
| `observed_5m_decisions` | *(verified internally in `_is_pair()`, L42–L46)* | `ABSENT_FROM_V3_REPORT` | `NOT_PERSISTED` | `UNVERIFIED` | `NOT_EXPOSED` | Checked `observed == expected` before V3 projection; absent from V3 JSON |
| `total_gross_modeled_r` | `gross_modeled_r_total` | `PRESENT_SCALAR` | `NOT_PERSISTED` | `UNVERIFIED` | `NOT_EXPOSED`; Atlas displays policy `Withheld — NOT_APPROVED` | Gross modeled R only; no fees/funding/slippage |
| `average_r_expectancy` | `gross_modeled_r_mean_per_q` | `PRESENT_DEFINED` | `NOT_PERSISTED` | `UNVERIFIED` | `NOT_EXPOSED`; Atlas displays policy `Withheld — NOT_APPROVED` | Mean gross R over `Q` |
| `win_rate` | `win_rate` | `PRESENT_DEFINED` | `NOT_PERSISTED` | `UNVERIFIED` | `NOT_EXPOSED`; Atlas displays policy `Withheld — NOT_APPROVED` | — |
| `profit_factor_r` | `profit_factor_r` | `PRESENT_DEFINED` | `NOT_PERSISTED` | `UNVERIFIED` | `NOT_EXPOSED`; Atlas displays policy `Withheld — NOT_APPROVED` | Defined in R; `UNDEFINED` when losing R is zero |
| `maximum_cumulative_r_drawdown` | `maximum_cumulative_r_drawdown` | `PRESENT_DICT` *(nested status not expanded in LOCAL check)* | `NOT_PERSISTED` | `UNVERIFIED` | `NOT_EXPOSED`; Atlas displays policy `Withheld — NOT_APPROVED` | Strictly cumulative modeled R (**not** equity/monetary drawdown) |
| `frequency_per_1000_expected_5m_decisions` | `frequency_per_1000_expected_5m_decisions` | `PRESENT_DEFINED` | `NOT_PERSISTED` | `UNVERIFIED` | `NOT_EXPOSED` | — |
| `holding_duration_1m_buckets` | `holding_duration_1m_buckets` | `PRESENT_DEFINED` | `NOT_PERSISTED` | `UNVERIFIED` | `NOT_EXPOSED` | Min / max / average 1m buckets |
| `modeled_exit_reason_counts` | `modeled_exit_reason_counts` | `PRESENT_DICT` *(nested keys not expanded in LOCAL check)* | `NOT_PERSISTED` | `UNVERIFIED` | `NOT_EXPOSED` | — |

### 2.3 Report-Level Aggregate Evidence (Distinct From Per-Lane Rows)

| Report-Level Field (`sf308_is_private_disclosure.py:617–633`) | Observed Trusted LOCAL V3 Status | PostgreSQL / API / Atlas Contract | Notes |
| --- | --- | --- | --- |
| `classification` (four-set outcome) | `PRESENT` | `NOT_PERSISTED` / `NOT_EXPOSED` | Single report-level summary across the 4 independent lanes |
| `assumption_sensitivity` (4 pairwise expectancy differences: 2 × `path_ohlc_minus_olhc_by_profile`, 2 × `raw_reference_minus_adverse_by_path`) | 4/4 `PRESENT_DEFINED` | `NOT_PERSISTED` / `NOT_EXPOSED` | Report-level non-pooled pairwise comparisons |

---

## 3. Inspection Limitations & Boundaries

- **Qualified LOCAL PASS (not exhaustive semantic proof):** The original generic v1 checker assumed `four_combinations`; the retained owner-private V3 bundle uses `scenario_sets` (`scripts/sf308_is_private_disclosure.py:556–604`). The adapted read-only LOCAL checker verified report/receipt integrity, `IS_ONLY` / `oos: SEALED` / `execution_valid: false`, four canonical lane identities, and structured field presence; it was not independently code-reviewed, and `PRESENT_SCALAR` / `PRESENT_DICT` presence does not establish nested semantic or mathematical validity.
- **Unverified layers:** Per-trade `r` inside raw local custody artifacts, `coverage_q_over_a` in the V3 report, and live local PostgreSQL/API state were not queried in this inspection (`UNVERIFIED`); no repeat private inspection is requested unless separately justified and authorised.
- **Permanently prohibited:** OOS economics, net-of-cost/funding/slippage PnL, monetary/equity drawdown, cross-lane pooling/averaging, and promotion to `execution_valid = true`.

---

## 4. Decision-Ready Recommendations to `00` for Conditional Successor [#491](https://github.com/harishkamathuk/signalforge/issues/491)

*No schema design, persistence, API, or disclosure authority is granted by this discovery document; all schema/contract details remain subject to `#491` design and independent `04.67` REV.*

1. **D-ECON-2 (Per-lane & report-level IS aggregate economics — RECOMMEND APPROVING SCOPED `#491` REFINEMENT AFTER `#451`):**
   - **Recommended scope:** Authorise `#491` (after Wave 1A `#451`) to design and persist **only** the verified V3 IS-only aggregate catalogue, strictly separating **per-lane rows** (4 separate lanes, never pooled) from **report-level metadata** (`classification`, `assumption_sensitivity`), exposed through existing `/v1/.../inventory` (zero new per-renewal `/v2` calls per CHL-02; Atlas UI deferred to Part 2).
   - **Mandatory contract invariants for `#491`:** Bind persisted records to exact study/qualification provenance (`study_id`, `qualification_id`, source/report SHA-256), enforce live revocation (`research_qualifications.valid`), preserve exact canonical decimal string representation (`Decimal`, zero binary floats), and fail closed on missing/invalid nested keys inside `PRESENT_DICT` fields (`cutoff_lifecycle`, `maximum_cumulative_r_drawdown`, `modeled_exit_reason_counts`).
   - **Explicit disposition of absent / unverified fields (zero implicit recalculation):**
     - `exclusion_fraction`: **OMIT** from V3-sourced ingestion (do not silently recalculate `X / A` without separate authority).
     - `expected_5m_decisions`, `observed_5m_decisions`: **OMIT** from V3-sourced ingestion (require separate authorised source admission if later needed; never fabricate).
     - `coverage_q_over_a`: **`UNVERIFIED`** in LOCAL check — omit by default, or admit only if explicitly verified present and canonical during `#491` authenticated ingestion.
2. **D-ECON-1 (Per-trade gross modeled `r` — RECOMMEND RETAINING `WITHHELD / NOT_APPROVED`):**
   - **Recommendation:** Retain `WITHHELD / NOT_APPROVED` for per-trade gross modeled `r` in `research_chart_lanes` and `/v2/.../chart` (preserving `research_chart.py:24,43`) unless `00` issues a separate explicit owner disclosure ruling.
   - **Rationale:** (a) Local per-trade `r` custody/DB state was not verified under `#464`; (b) exposing per-trade gross modeled `r` across thousands of individual decisions carries higher misinterpretation risk (`execution_valid = false`, gross of fees/funding/slippage) and is unnecessary for Part 1 study-level assessment; and (c) keeping per-trade `r` withheld bounds `#491` strictly to the already-disclosed V3 IS aggregate bundle.
3. **Part 2 Atlas disclosure wording (deferred):** Once Part 1 is accepted, Part 2 may extend Atlas to display truthful API-driven availability states (`AVAILABLE`, `WITHHELD / NOT_APPROVED`, `UNAVAILABLE / NOT_PERSISTED`, `UNDEFINED`) alongside the existing policy notice.
