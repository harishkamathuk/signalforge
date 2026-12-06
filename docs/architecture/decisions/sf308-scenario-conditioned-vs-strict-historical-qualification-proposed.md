# PROPOSED ADR — Scenario-conditioned research versus strict historical execution qualification

- **Status:** PROPOSED / NON-OPERATIVE — independent Conversation 04 scientific review and explicit Conversation 00 acceptance pending.
- **Date proposed:** 6 December 2026.
- **Work item:** [SF-308 #308](https://github.com/harishkamathuk/signalforge/issues/308).
- **Authorisation:** [00 Stage 1 documentation-only #7452166426](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7452166426); [methodological REC #7449074132](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7449074132).
- **Baseline:** `e88e8ad74f5ce5064b4a65cf3c4afc4b17acf695`.
- **Companion:** [Proposed SF-308 scenario-conditioned scientific contract v2](../../research/sf308-scenario-conditioned-scientific-contract-v2.md).
- **Relation:** prospective separation; **does not supersede, amend, waive or reinterpret existing ADR-011 strict historical execution qualification** until owner acceptance and subsequent separately authorised implementation.
- **Decision owner:** Conversation 00; **independent scientific reviewer:** Conversation 04; **documentation owner:** Conversation 02.

## Context and original decision

The existing SF-308 V1 gross-modeled-R preregistration asks a conditional, four-population question for BTCUSD using declared 1-minute hypothetical path policies `BTC_OHLC_PATH_V1` and `BTC_OLHC_PATH_V1`, crossed with `REFERENCE_RAW` and `ADVERSE_RAW`. Scenario outcomes are research-only: they do not establish observed intraminute chronology, broker fills, fees, net returns or an executable trading advantage.

The existing scientific admission additionally requires independently complete ADR-011 strict eligible-minute evidence from a `FAIL_CLOSED_V1` runner. This was deliberate protection against inventing price ordering and against silently treating ambiguous opportunities as historical fills. The strict lane remains valid and necessary whenever the claim concerns observed/independently eligible historical execution rather than a stipulated hypothetical path.

During the original-source V4 single-scenario diagnostic, the scenario writer and saved readback completed; independent strict coverage terminated early with an `entry_vs_invalidation` classification, leaving indeterminate eligibility. Existing verifier `STRICT_COVERAGE_INCOMPLETE_WITHHOLD` fired. This is an **operator-reported, bounded predicate result**, not independently established ground truth about which intraminute event actually occurred or proof of a software defect. V4's outcome and the frozen shorter-prefix intersection do **not** retrospectively qualify any V1–V4 economic evidence.

## Proposed decision — prospectively separate estimands

**Propose:** For the explicitly labelled `SCENARIO_CONDITIONED`, `execution_valid=false` SF-308 research estimand, replay each approved scenario's declared within-minute ordering consistently through opportunity entry, invalidation, expiry, stop, target, and exits. A failure to independently resolve historical intraminute ordering is **not by itself** a mandatory disqualifier for a valid hypothetical scenario result; strict evidence remains independently produced or referenced as sensitivity/qualification information where available, and its unknown state must never be converted into a verified eligible event.

**Retain without weakening:** ADR-011 `FAIL_CLOSED_V1`, strict E/I/? semantics, and independent strict-admission requirements for observational or execution-valid historical claims. No hypothetical result may be relabelled `STRICT_QUALIFIED`, `execution_valid=true`, realised P&L or actual historical fills. A different research estimand requires a distinct calculation/contract identity and complete prospective scientific contract, not an in-place reclassification of withheld V1 outputs.

The proposed population is **scenario-conditioned**, not an independently strict-eligible subset. Every IS opportunity generated under unchanged completed-candle strategy/lifecycle rules enters its corresponding scenario denominator; only genuinely qualifying IS-contained CLOSED outcomes contribute to conditional gross modeled R. Rejected/expired/censored/ambiguous/missing outcomes remain visible in reconciliation rather than being silently discarded. This removes one proposed strict dependency, **not** source-quality, provenance, custody, anti-selection, completeness, no-lookahead or disclosure requirements.

## Alternatives considered

1. **Retain mandatory strict independent eligibility for all estimands.** Maximum conservatism, but potentially makes declared-path scenario research inadmissible precisely when an unobserved order is the subject of the hypothetical. Still the correct gate for strict observational/execution-valid claims.
2. **Assume OHLC/OLHC and waive all strict/source validation.** Rejected: risks inventing execution validity, selective opportunity omissions and releasing provisional or unsupported economics.
3. **Apply narrow bounded-flat strict continuation where proven.** May be a legitimate separately versioned strict inference in cases in which every admissible branch closes flat, but is not a general substitute for conditional-path research; applicability to the V4 event is unproven.
4. **Separate conditional scenario qualification and independent strict qualification.** **Proposed** smallest defensible change, subject to 04 scientific challenge and explicit 00 acceptance of the exact v2 contract.

## Consequences and limitations

- OHLC and OLHC are **two stipulated paths**, not exhaustive possible intraminute paths, nor mathematical lower/upper bounds on actual performance. They must remain non-pooled, non-selected populations, alongside both independent RAW sensitivity profiles.
- A single minute can have several event orders consistent with the same OHLC; the proposed estimand is conditional on the explicit deterministic interpolation/order rule, not identified from raw market observation.
- Prospective scenario qualification requires a source audit and complete causal decision/path replay, named path/model version, full scenario denominator and IS cut-off reconciliation, independently verified canonical evidence and separate release authorisation. Unknown evidence or inconsistent reconstruction remains **WITHHELD/INVALID**; do not turn a hard scientific problem into an unconditional pass.
- Comparisons across four scenarios are sensitivity analyses. Agreement does not prove execution realism, profitable tradability, upper/lower bounding or robustness to all possible paths.
- Sample selection is dangerous: a conditional qualifying CLOSED cohort is not the full signalled cohort. Reporting `A_s`, `B_s`, `Q_s`, `X_s` and `f_s` with all lifecycle disposition categories is mandatory.
- Existing V1 thresholds (minimum 100 qualified closed, exclusion cap 25%, mean ±0.10R with same-direction unanimity) have **not** been independently accepted for the new scenario denominator. V2 proposes retaining the numerical values as **pending explicit owner disposition**, not as a presently operative criterion.
- All four original historical attempt roots, V4 rejected evidence, existing ADR-011 and live/source-controlled runtime contracts remain untouched; no re-use of historic protected data as v2 results or training/parameter tuning.

## Approval and activation boundary

This document and companion contract are **PROPOSED, non-operative and do not change the existing runtime scientific gate**. Stage 1 authority permits a documentation-only PR, **not** its merge or the activation of any amended verifier/reporting code. Required sequence: (1) proposed docs PR; (2) 04 independent scientific ACCEPT/MODIFY and 00 explicit scientific/threshold acceptance of exact revisions; (3) documentation FIN only after owner gate; (4) separately authorised minimal qualification/reporting IMP, review and FIN; (5) fictional adversarial scientific readiness; (6) separate owner protected-study decision for a frozen historical window. No automatic progression.

Scientific acceptance requires all falsifiable acceptance criteria in the companion contract, including ambiguous-entry order cases, stop/target order cases, complete eligibility/reconciliation, non-pooling, IS-boundary censoring, unknown authentic source denial, forged evidence denial, and sealed-OOS release controls. Existing `T09b=UNPROVEN_NOT_PASS`; IS economics `WITHHELD`; OOS `SEALED`; #308 OPEN/HOLD; no Gate E, PAPER or live authority.
