# ADR-012 — Scenario-conditioned research versus strict historical qualification (PROPOSED)

**Status:** PROPOSED — NON-OPERATIVE; independent 04 review and explicit 00 acceptance pending.
**Work item:** [SF-308 / #308](https://github.com/harishkamathuk/signalforge/issues/308)
**Authoring authority:** [00 Stage 1 #7452166426](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7452166426); methodological REC [#7449074132](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7449074132).
**Drafted against:** `develop@e88e8ad74f5ce5064b4a65cf3c4afc4b17acf695`.
**Companion:** [SF-308 scenario-conditioned scientific contract v2](../../research/sf308-scenario-conditioned-scientific-contract-v2.md) — also PROPOSED.
**Changes to accepted ADR-011, v1 preregistration, strategy, source or runtime:** NONE by this PR.

## Context and original decision

[Accepted ADR-011](ADR-011-historical-execution-and-ambiguity-semantics.md) correctly observes that one-minute OHLCV establishes price-level reachability, but generally not the chronology of two reachable levels. For *assumption-independent historical execution* it prohibits manufacturing event order, uses explicit determinate/ambiguous classifications and fail-closed continuation. Its independent strict eligibility calculation is valid for that distinct observational claim.

[SF-254's scenario architecture proposal](../execution-scenario-modelling-contract-proposal.md), [the prior proposed ADR-011 scenario addendum](ADR-011-scenario-execution-proposed-amendment.md) and [the scenario-validation proposal](../../validation/btc-momentum-baseline-v0-scenario-validation-v0-proposal.md) describe a separate research-only calculation: first explicitly assume a versioned intraminute path, then calculate conditional lifecycle outcomes without asserting that the path actually occurred.

The [frozen SF-308 v1 preregistration](../../research/sf308-gross-modeled-r-study-prereg-v1.md) nevertheless requires *complete independently assessed* ADR-011 strict eligibility before releasing any of four path-conditioned gross-R results. Under original v1, `Q` is independently eligible, IS-contained CLOSED and `X=A-Q`. This was a deliberately conservative safeguard against treating hypothetical fills as observed opportunities, misleading selection of resolved trades, and inadvertent promotion of provisional source to execution-valid evidence.

The one authorised v4 `BTC_OHLC_PATH_V1 / REFERENCE_RAW` diagnostic on the original full-year configuration reached canonical write/readback, then returned `SCIENTIFIC_WITHHELD` at independent IS verification. Subsequent owner-operated, read-only inspection of preserved v4 staging (not an independently authenticated T2 result) reported first predicate `STRICT_COVERAGE_INCOMPLETE_WITHHOLD`, early strict termination reason `entry_vs_invalidation`, indeterminate subsequent strict eligibility, and an intersection with the prospectively identified 60-calendar-day [2025-10-31, 2025-12-30) comparison prefix. This does **not** prove a defect in ADR-011, nor qualify historical economics. See [00 bounded REC decision #7446948114](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7446948114).

## Decision proposed for separate acceptance

**Propose two distinct estimands and evidence namespaces, not a weaker version of one estimand.**

1. **Scenario-conditioned research estimand:** For a *predeclared* dataset/window, frozen strategy and one explicitly identified OHLC or OLHC path plus RAW fill profile, determine the complete hypothetical opportunity and outcome population that *would follow under those assumptions*. This is a conditional counterfactual calculation: `SCENARIO_CONDITIONED`, `execution_valid=false`. Declared path order, not independent strict chronology, resolves modeled entry versus invalidation, entry versus expiry, post-entry stop versus target, and related supported crossings. An undecidable/unsupported case under the declared model must fail/appear in completeness accounting; it may not be silently omitted.
2. **Strict historical execution estimand:** What lifecycle facts can be established independently of invented intraminute path ordering? Accepted ADR-011 remains the sole strict authority, with `FAIL_CLOSED_V1` semantics and separately identified `BOUNDED_FLAT_V1` where applicable; no scenario inference may become strict, observational, PAPER/LIVE or execution-valid evidence.

**Proposed v2 admission separation:** Independently proven complete ADR-011 strict coverage should **not** be a mandatory scientific gate on scenario-conditioned results whose order is explicitly defined by their hypothetical paths. A strict companion may remain separately reported as a reference/sensitivity measure with its own denominator, uncertainty, producer and status. Failure of strict coverage cannot automatically disqualify a correctly scoped scenario counterfactual. This change **does not** waive authentic source-quality science, deterministic completed-candle strategy decisions, declared-path completeness, T2 provenance/custody, fail-closed invalidity, or confidentiality/release gates.

This is only a *candidate normative decision*. It has no effect on accepted ADR-011, operative SF-308 v1, already withheld evidence or source code before specific 00 acceptance, eligible document FIN and a separately authorised implementation.

## Rationale and alternatives

- **Retain mandatory independent strict denominator for all scenario economics (current v1):** strongest single barrier against treating assumed chronology as observed execution; however can censor or invalidate the entire counterfactual study for exactly the ordering ambiguity the hypothesis set out to model, making the intended conditional estimand unreachable. Preserve it for strict historical claims, not automatically for conditional claims.
- **Remove all independent safeguards:** rejected. It would permit unqualified input data, fabricated chronology, selectively counted opportunities, unsupported model transitions and unauthenticated economic disclosure.
- **Choose a favorable path, treat OHLC/OLHC as exhaustive, or compute an observed return interval from them:** rejected. Neither ordering is known to be real, and two monotone orderings do not enumerate every price trajectory compatible with a one-minute candle.
- **Use only `BOUNDED_FLAT_V1` to continue strict execution:** useful narrowly when accepted all-paths-flat preconditions hold, but not a general solution to a distinct conditional scenario estimand; changing the strict runner would alter calculation identity and requires its own authority.
- **Chosen prospective direction:** separate conditional and observational estimands, retain the strict reference as optional independent sensitivity/reporting evidence, and enforce scenario-local completeness/denominator and custody checks as fully as the new scientific claim requires.

## Boundary of permissible interpretation

An OHLC or OLHC result is **not** an actual sequence of trades, an observed high/low ordering, a strict historical fill, an upper/lower bound on all possible actual outcomes, realized R, net P&L, profitability, tradability, or PAPER/live readiness. RAW profiles are diagnostic: `REFERENCE_RAW` (0 bps extra slippage) and `ADVERSE_RAW` (10 bps adverse for entry and exit) do not independently resolve historical tick size, funding, fees, spread, liquidation or actual fills.

A legitimate outcome of the conditional study can be negative, inconclusive, invalid, or withheld. Neither four-lane agreement nor positive modeled R overrides source/custody deficiencies or creates an execution-valid claim. No cherry-picking of path, profile, opportunity, window or OOS is allowed.

## Non-negotiable invariants

- Freeze `btc_momentum_baseline_v0` signal/indicator and completed-5m decision rule, one ARMED/OPEN position, next-candle validity, original entry, signal-low invalidation/stop, modeled-fill-based 1.5R target, no UTC-midnight reset or compulsory daily exit. Preserve all rejected/expired/blocked/open lifecycle results. No parameter optimisation or changed risk semantics.
- Preserve typed, versioned path rule, gap/tie/cutoff and RAW fill application. OHLC O→H→L→C and OLHC O→L→H→C are hypothetical monotone sequences *within each one-minute candle*; no fictitious timestamps or provider ticks.
- Qualify the genuine independently audited canonical one-minute source, completeness of source classification, deterministic one-minute aggregation to completed five-minute candles, original source/strategy/config/engine/mode/assumption/profile/version identities and zero lookahead. Evidence gaps must not mean “nothing happened”.
- Freeze original study source, pre-roll and IS/OOS boundaries. Any alternative shorter study requires a separate prospective owner decision; the historic 60-day prefix inspection is not such a study and not a qualified 90-day result.
- Record all scenario-created and blocked opportunities, terminal/nonterminal states, exclusions, censoring and unsupported transitions per lane without pooling. Preserve lossless canonical result/companion binding, producer authentication, original source/custody proof, worker receipt, parent acknowledgement, detached verification, non-overwrite and audit.
- Apply release controls independently of scientific classification: no protected IS report before separate release approval; OOS remains sealed. Invalid/incomplete canonical/custody evidence fails closed. v1–v4 failed attempt roots, old result identities and scientific withholding are immutable and may never be retrospectively relabelled.

## Consequences and required future work (NOT authorised here)

If accepted, a separate SF-308 v2 normative contract must define `A`, `B`, `Q_s`, `X_s`, `f_s`, sampling/materiality thresholds, complete cohort conservation, output taxonomy and independent falsifiable tests. Any numerical threshold reuse is a **prospective owner decision**, because changing `Q` from “independently strict eligible” to “scenario-conditioned qualified CLOSED” changes the sampled population even when numerals remain the same.

Following explicit scientific 00 acceptance and documentation FIN, only a *new separately authorised engineering scope* may update eligibility/verifier/reporting code, with independent 04 review and synthetic/fictional tests. Any later protected execution, original 365-day or prospective shorter-window variant, new grants and economic release require separate owner gates. No migration that changes past V1–V4 withholding labels is allowed.

## Falsifiable review obligations before accepting this ADR

1. Demonstrate with fictional valid source that an `entry_vs_invalidation` bar may be strict-indeterminate yet both declared scenario paths yield deterministic, traceable (potentially different) conditional results, without lifting any strict runner requirement for observational claims.
2. Verify opening gaps, equal-level/tie rejection, invalidation versus entry, post-entry stop versus target, final one-minute Close → completed five-minute expiry → next Open, and no retroactive path access.
3. Prove every signaled opportunity is assigned exactly one lifecycle/accounting outcome per lane and that blocked actionable decisions remain separate.
4. Show authentic source science, unsupported/missing bar, hash mismatch, resource exhaustion, wrong revision/grant, missing T2 receipt/parent ACK and unauthorized IS/OOS release still fail closed.
5. Demonstrate that independently strict failure does not masquerade as observed validation and cannot be hidden in conditional research reporting.
6. Verify same source with different path/profile generates distinct reproducible IDs; an owner-approved amended cohort cannot inherit the v1 result ID or retrospectively accept v4 staging.

## Review and adoption record

- 02 documentation-only PR: **pending review**; this file is a proposed decision, not accepted architecture.
- 04 independent scientific verdict: **PENDING**.
- 00 scientific-contract and threshold acceptance: **PENDING**.
- Documentation FIN/merge: **NOT AUTHORISED** by Stage 1.
- Implementation and protected study: **NOT AUTHORISED** by Stage 1.
