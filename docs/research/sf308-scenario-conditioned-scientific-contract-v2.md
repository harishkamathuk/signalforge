# SF-308 — Scenario-conditioned scientific contract v2 (PROPOSED / NON-OPERATIVE)

**Status:** PROPOSED ONLY. Not accepted, executable, reportable or a replacement for operative [SF-308 v1 preregistration](sf308-gross-modeled-r-study-prereg-v1.md).
**Linked work item:** [#308](https://github.com/harishkamathuk/signalforge/issues/308).
**Owner authority:** [00 documentation-only Stage 1 #7452166426](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7452166426); [methodological REC #7449074132](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7449074132).
**Proposed architectural rationale:** [ADR-012](../architecture/decisions/ADR-012-scenario-conditioned-research-versus-strict-qualification-proposed.md) (also non-operative).
**Draft baseline:** `develop@e88e8ad74f5ce5064b4a65cf3c4afc4b17acf695`.
**Acceptance:** independent Conversation 04 scientific ACCEPT on exact document revisions, then explicit Conversation 00 scientific-contract and threshold decision, then eligible documentation FIN/merge. No stage is implied by a draft PR or green CI.

## 1. Falsifiable scientific question and estimand

For *each* predeclared pair `s = (hypothetical path, RAW profile)`, what is the complete distribution of strategy-generated opportunity states and IS-contained **hypothetical gross price-distance R** when authentic canonical one-minute traded-price OHLCV is traversed according to that declared path and modeled fills use that declared profile?

This estimates **conditional behavior given model assumptions**, not realized trades, observed within-minute chronology, strict historical eligibility, a worst/best bound across all possible paths, fees/funding-inclusive returns or a deployable trading edge. Differences between OHLC and OLHC quantify sensitivity **only to these two selected paths**, not total historical ambiguity. The strict observational result has a different estimand and cannot be pooled, relabelled or used as this study's admission denominator.

**Proposed scientific change versus v1:** an independent ADR-011 `FAIL_CLOSED_V1` strict-eligibility PASS is not a prerequisite to the *scenario-conditioned* estimand. The strict report retains its separate versioned identity, may be reported as independent context/sensitivity if already legitimately produced, and must never be passed off as conditional or execution-valid results. The removal applies only to the cross-estimand dependency; every other source-science, conditional-model, custody, secrecy and release gate still applies. No retrospective use of previously rejected staged evidence.

## 2. Source, frozen design and study boundaries

- Original audited provider/source: SF-088 Delta Exchange India BTCUSD product 27, `generation-0001`, traded-price basis, one-minute canonical OHLCV, `SF095_ORIGINAL_AUDITED`; original audit SHA-256 `cecc741b67e394e93fa73d578c6c710a806c46b8a26712830d508048de8269e7` and dataset content hash `85d89887078504385a5023eaba007ffcdeeb7f4c67689c79cd5db9a407c999f9`. Provenance identity is a necessary precondition, not sufficient scientific source qualification. Never substitute venue, contract, price type, period, acquisition or provisional metadata.
- Study source window (UTC): `[2025-10-30T00:00:00Z, 2026-10-30T00:00:00Z)` (365 days). Pre-roll `[2025-10-30, 2025-10-31)`; measured IS `[2025-10-31T00:00:00Z, 2026-07-01T00:00:00Z)`; sealed OOS `[2026-07-01T00:00:00Z, 2026-10-30T00:00:00Z)`. IS/OOS division is not optimisable. Existing prospective SF-260 candidate `[2025-10-31, 2025-12-30)` is 60 calendar days, a *different* feasibility reference; it has not been separately run/qualified as SF-308, and it is not a retrospectively accepted “90-day” study. Any future 90-measured-day contract must identify its exact boundaries prospectively with owner authority.
- Frozen strategy `btc_momentum_baseline_v0 / 0.1.0-experimental`, accepted configuration and deterministic five-minute completed-candle/indicator calculation. No signal, parameter or event semantics are amended here. The source is diagnostic and remains `execution_valid=false`.
- Four separately registered lanes: `BTC_OHLC_PATH_V1 / REFERENCE_RAW`, `BTC_OLHC_PATH_V1 / REFERENCE_RAW`, `BTC_OHLC_PATH_V1 / ADVERSE_RAW`, `BTC_OLHC_PATH_V1 / ADVERSE_RAW`. Paths are `O→H→L→C` and `O→L→H→C` inside **each one-minute bar**, not a five-minute reconstructed bar. Every lane receives the same frozen canonical input, completed-candle opportunities and IS/OOS boundaries, but retains its own path/profile identity and conditional results. No pooling, replacing, outcome-dependent path selection or selective re-runs.
- Freeze each path's exact scenario/version (as registered), explicit five subpolicy ID/version pairs and semantic hash, calculation version, source audit and dataset hash, strategy/config/indicator/aggregation revisions, RAW profile ID/version and full semantics, source window and finite resource policy before exposure. All identities must match the source-controlled registry; `_V1` in an ID is not a substitute for an explicit version.
- `REFERENCE_RAW / 1.0.0`: 0 bps extra entry/exit slippage. `ADVERSE_RAW / 1.0.0`: 10 bps adverse adjustment once to entry and once to applicable stop/target exit; post-fill target derives from the resulting modeled entry price. Historical effective-dated tick applicability is unresolved: do not silently apply a present-day tick rule, and do not turn RAW research into execution-valid evidence.

## 3. Strategy and lifecycle contract — unchanged

Use the accepted BTC strategy and typed strategy-facing intent, not copied simulator-specific trading rules. A completed five-minute candle may generate the known qualifying momentum setup. One active ARMED or OPEN opportunity maximum; no pyramiding. The strategy owns raw entry/trigger, pre-entry invalidation at the signal candle low, validity through the immediately following completed five-minute candle, stop at that signal low, and post-fill `target = modeled_entry_fill + 1.5 × (modeled_entry_fill - stop)`. Non-positive modeled risk is rejected. A position exits only STOP or TARGET; continuous 24x7 time, no UTC-midnight reset, compulsory daily exit, maximum holding limit or future lookahead.

Use each scenario's explicit ordered path crossings for trigger versus invalidation, entry versus stop/target, target versus stop and gap behavior. At observed bar Open, apply the registered gap rule; at equal-price ties apply the registered tie policy or explicit unsupported disposition, never pick a favorable order. No fabricated sub-minute event timestamps. At five-minute validity boundary: process last constituent one-minute Close, expire still-ARMED prior setup at the known boundary, then evaluate newly completed five-minute candle for a fresh setup that may access only the *next* minute's Open. An OPEN position blocks another setup. Invalidation is a **pre-entry** rule; once an entry is accepted, stop/target/lifecycle precedence is governed by accepted shared rules. Unknown crossing/time cutoff, missing bar, corrupt source, contradictory assumptions or resource exhaustion must be explicit invalid/unsupported rather than invented flat/no-trade events.

## 4. Mandatory scientific source and method admission

Qualification of *scenario input and conditional method* is required even though strict observational eligibility is not.

1. **Authentic source:** Independently authenticate the pinned original audit, content/manifest identities, provider/venue/product and traded-price basis. Independent source-quality producer must explicitly assess each required IS canonical one-minute bucket with a valid disposition, reconcile grid positions, missing/duplicate/corrupt/incomplete minutes and counts, and prove the required IS source complete/qualified. Missing proof, global `NOT_ASSESSED` without independently demonstrated IS completeness, or an unqualified required IS minute ⇒ `WITHHELD`. An OOS problem must not be silently claimed isolated without independently authenticated separation; no OOS economic inspection is permitted.
2. **Deterministic causal decisions:** Reconstruct five-minute candles only from completed one-minute bars; compare against frozen five-minute close/indicator and strategy decisions, source/canonical identities and ordered replay. Provenance, pre-roll, clock, strategy/config and aggregation evidence must reconcile. Future bars/OOS outcomes cannot affect IS decisions.
3. **Complete explicit-path model:** Verify exact registered subpolicies, RAW application, state transitions, no unhandled ties/unknown event ordering *under the declared path*, no unsupported transitions, budget exhaustion, partial output, silent filtering or failed causal trace. Model unsupported count must be zero under the proposed first-study completeness rule; otherwise the relevant lane is `INVALID` or `WITHHELD` according to the specified failure type, not eligible to publish an optimistic subset. The complete historical result must have a deterministic terminal state, including explicitly OPEN/ARMED if applicable; do not invent a terminal fill.
4. **Independent strict reference:** May carry an independent `STRICT_COMPLETE / STRICT_AMBIGUOUS / STRICT_INDETERMINATE / NOT_ASSESSED` status and separate numerator/denominator. Its missing or incomplete result may restrict *observational* conclusions but is **not** the scenario-conditioned admission gate. Strict proof is neither converted into a path assumption nor falsely reported as passed. The v1 `STRICT_COVERAGE_INCOMPLETE_WITHHOLD` remains the correct disposition under operative v1 and for strict claims.
5. **Integrity and custody:** Canonical v2 run/result/source-science companion byte identities, pre-run input manifest and immutable code/contract/version lineage, non-overwriting storage, authoritative guarded parent/worker, 0700/0600 private custody, T2 worker receipt and parent ACK, and an independent detached saved-byte verifier with exact source/revision/grant ties. A hash-consistent saved set without authenticated producer/T2 custody is NOT an admissible protected study.
6. **Release and secrecy:** Scientific scenario qualification is not permission to reveal modeled IS economics. A separate 00 release authority must authenticate study/contract/revision/recipient/grant and original saved bytes. Sealed OOS remains inaccessible; no OOS selection proxies, path-ranking, trades, raw source or unauthorized economic summaries. Deny by default on missing authority.

The above are **candidate future v2 acceptance rules**, not executable changes to the existing guards, `verify_v2_structure`, ER/G controls or v4 staging.

## 5. Complete IS populations and denominators

For each lane `s`, use a fixed common frozen stream of completed-five-minute actionable decisions. Define:

- `A_s` — number of *distinct IS-created actionable opportunities* admitted into ARMED state under the accepted one-position-at-a-time lifecycle and the declared scenario path; created by signal completion at or before the IS split only if that completed decision is in the accepted fixed opportunity stream. For cross-lane differences due to earlier hypothetical position states, preserve full event-level explanation rather than requiring A values to match. Record each created opportunity ID exactly once.
- `B_s` — count of otherwise actionable completed-candle signals blocked by a pre-existing ARMED/OPEN position under lane `s`. **B is not in A**, and cannot enter `Q_s` or `X_s`. Blocked decisions must have a unique causal blocker/state and be counted, not silently ignored.
- `Q_s` — count of distinct `A_s` opportunities whose declared-path outcome is valid, supported, source-qualified, and **CLOSED with both entry and exit within IS** under approved stop/target and fill economics. `Q_s` is **scenario-qualified**, not independently ADR-011 strict-eligible. No OOS outcome may qualify an IS `Q_s`; do not use an exit at or after the exclusive IS split. Censored, OPEN, ARMED, EXPIRED, REJECTED or unsupported are not `Q_s`.
- `X_s = A_s - Q_s` — all created opportunities **not counted in** `Q_s`, including expired without entry, rejected non-positive risk, not entered, still OPEN/ARMED at IS split, boundary-censored trades, unsupported/uncertain, and any other legitimate nonqualified state. Do not assign a fabricated zero-R economic fill to `X_s`; preserve each reason and state in mutually exclusive counters.
- `f_s = X_s/A_s` if `A_s > 0`; otherwise **undefined**, never zero. `A_s = Q_s + X_s` exactly. Record `B_s` separately and preserve the count of all qualifying completed-candle decisions as `A_s + B_s` **only after proving** every otherwise-actionable signal is assigned to exactly one of these categories and no other accepted explicitly recorded exclusion applies.
- For clarity, candidate supporting counters partition `X_s` by terminal state and explicit boundary cause, with exhaustive disjoint membership; any new unsupported category requires an explicit scoped schema/contract decision, not an invisible “other” drop.

**Proposed hard invariants:** One opportunity cannot be counted twice or move between `Q_s` and `X_s` by retrospective choice. Every `A_s` outcome is internally linked to a unique causal signal and path, and `Q_s ⊆ A_s`. Every `B_s` links to a blocked completed-candle decision and pre-existing position. No cross-profile or cross-path trade mixing. Withholding or invalidity in any lane cannot be bypassed by dropping that lane, shrinking `A_s`, selecting only favorable `Q_s` or publishing the rest.

**Denominator migration warning:** The numeric thresholds of v1 are not semantically conserved because its `Q` was independently strict eligible while proposed `Q_s` is scenario-qualified. Even if `A_s` stays similar, `Q_s`, `X_s`, `f_s` and total R may change; no historical v1 result or previous 04 scientific acceptance may be relabelled as v2.

## 6. IS boundary censoring, exclusions and selection

The original IS cohort is formed by completed-five-minute signal end `<=` the IS/OOS split, subject to accepted causality: a signal at the boundary does not access the preceding interval and a new entry cannot be made retroactively. A modeled entry and exit both require one-minute bucket start **strictly less than** the split for IS-contained CLOSED qualification. An existing opportunity that would close after the split is **boundary censored using information available before the split only**; classify it as non-`Q_s` with retained causal state, not as an IS winner/loser or as a fictitious exit. An OPEN/ARMED position at the boundary also remains non-`Q_s`.

Exclude only predeclared categories from the `Q_s` numerator, **never the `A_s` denominator**; report counts by reason. Legitimate non-`Q_s` includes expiry, rejection, nonentry, terminal OPEN/ARMED, boundary censoring and unsupported cases, while scientific invalidity/unsupported may independently block publishing the entire lane. Missing source cannot be treated as a zero-action interval. Contradictory or unsupported path, lifecycle or source evidence is not an optimistic discretionary exclusion.

Sampling and coverage are properties of each complete conditional cohort, not reasons to suppress inconvenient outcomes. Measure `A_s`, `B_s`, `Q_s`, `X_s` and censor/unsupported categories in each of the four lanes. Show any dependence of results on path or RAW profile as **sensitivity**, not a ranking of actual probabilities or evidence that these two paths bound real performance. No window optimization, after-results selection, cross-scenario pooling or OOS leakage.

## 7. Proposed materiality and sample adequacy — explicit owner gate

**OWNER DISPOSITION PENDING.** Original v1 owner-approved numbers were `Q >= 100`, `4X <= A` (at most 25% nonqualified), and average unrounded signed gross-R materiality `±0.10R` across all four lanes; operative v1 `Q` is independently eligible. This draft **recommends provisionally retaining the numeric values for a distinct prospectively adopted v2 research contract**, applied to scenario-qualified `Q_s`/full `A_s` separately for each lane, **but these numbers are NOT accepted for the new denominator**. 04 must critically assess adequacy, independence, censoring bias and altered estimand; 00 must explicitly accept or amend them before any implementation, protected exposure or report.

Conditional proposal **only if** owner approves that disposition:

1. After complete authentic scientific source, method, custody and IS release gates, compute `Q_s`, `X_s`, `A_s`, and `f_s` separately for every lane. `A_s=0`, undefined `f_s`, any `Q_s<100`, any `4X_s>A_s`, no complete eligible sample, or conflicting lane interpretations ⇒ `INCONCLUSIVE`, not positive or negative. Under-sampling is not solved by pooling four non-independent lanes or selecting a favorable subset.
2. Let `R_s` be the exact *unrounded sum* of each `Q_s` outcome's signed modeled gross R under that path/profile (not actual or realized R; no fees/funding/net).
3. `POSITIVE` **only if all four** separately qualify and `R_s >= 0.10 × Q_s`. `NEGATIVE` **only if all four** separately qualify and `R_s <= -0.10 × Q_s`. Otherwise `INCONCLUSIVE`; mixed directions, effects below threshold, or opposite signs are not an average or “winner”.
4. Preserve stronger outcomes precedence: canonical/source/custody/identity/contract corruption ⇒ `INVALID` (no economics); authentic essential source science unqualified or withheld, no authorised release ⇒ `WITHHELD`/fixed generic `RELEASE_BLOCKED` as appropriate, not an economic conclusion. Method `SCENARIO_METHOD_VALID / INVALID / INCONCLUSIVE` is a **separate** evidence tier; method validity alone never asserts a positive economic result.
5. Because the four lanes share observations and their modeled trades can be correlated, their unanimous threshold agreement is at best a conditional robustness screen, **not four independent statistical confirmations or a calibrated confidence interval**. No declaration of statistical significance is justified by the 100-count minimum without a separately specified dependence-aware method.

Neither `Q_s` threshold, `X_s/A_s` allowance nor `±0.10R` may be silently inherited in code or report contracts. If 04 finds them indefensible for changed denominators, recommend an exact prospective replacement to 00; **do not** retrofit thresholds to v4 or inspect protected outcomes to choose them.

## 8. Output taxonomy, custody and anti-selection gates

Per-lane candidate output carries clearly distinct sections:

- Source-qualified evidence, full canonical one-minute/derived five-minute grid, gaps and audit identities.
- Scenario model and every versioned assumption/profile; deterministic input run ID; complete causal opportunity/blocked trace and `A_s+B_s` reconciliation; all `Q_s`/`X_s` and censor/unsupported counts.
- Strict observational status and its own masks/denominators **separately where legitimately available**, never used as a hidden filter on `Q_s` and never represented as execution-valid from scenario data.
- Gross modeled R of `Q_s` only **after** source/science/T2/full-custody/recipient/release gates; IS-only allowlisted statistics. No raw market data, unsealed OOS, broker fills, net profits or P&L.
- Final study classification in `INVALID / WITHHELD / INCONCLUSIVE / POSITIVE / NEGATIVE` with immutable evidence of why; non-economic operational status does not imply a publishable result.

The input-only pre-run manifest binds approved strategy, source identity, audited provider, windows, all four frozen lanes (as study design), each full path/profile, exact engine calculation identity, resource policy and revision. Separate canonical result IDs bind the outputs and their producer. A change of scientific contract/denominator **must** produce a distinct v2 contract/result namespace and cannot reuse source-controlled v1 “complete” receipts. An authenticated V2 receipt/parent ACK may be defined only by separately authorised implementation; neither is fabricated by this document.

Every attempt, denial, source-quality failure and approval must remain durable and auditable. Never recycle consumed v1–v4 grants, reclassify v1–v4 withheld staging, overwrite prior roots or source, release aggregate OOS outcomes, or turn a diagnostic source into live-ready execution evidence. Any IS release retains distinct 00 approval and follows explicit owner-only confidentiality rules. Default denial on mismatch.

## 9. Falsifiable fictional and adversarial review acceptance criteria

The following are **prospective** executable-test requirements for a separately authorised Stage 4 IMP. Stage 1 only drafts the scientific contract; no test implementation or protected run is authorised here.

| ID | Fictional scenario / verification | Required finding |
| --- | --- | --- |
| AC01 | One valid 1m candle reaches both entry and invalidation; strict FAIL_CLOSED cannot order them, OHLC versus OLHC assume opposite traversal | Both paths yield deterministic conditional lifecycle under their predeclared rules; strict remains ambiguous/unqualified and is never coerced into scenario result |
| AC02 | Same candle reaches entry, stop and target, including bar-open gaps | Declared monotone path and filled-price-based target determine sequence; no fabricated timestamps, unsupported ties explicitly rejected |
| AC03 | Equal-level crossing or unrepresentable within-minute cutoff | Explicit registered tie/cutoff resolution or fail-closed unsupported, never favorable implicit fallback |
| AC04 | Last 1m Close of validity candle followed by completed 5m signal | Prior ARM expires first, independent fresh setup only sees next 1m Open; no lookahead or double count |
| AC05 | Distinct CREATED, BLOCKED, EXPIRED, REJECTED, OPEN/ARMED and split-censored opportunities | `A_s=Q_s+X_s`; `B_s` disjoint; every qualifying decision and outcome accounted once per lane |
| AC06 | A valid strict-indeterminate source interval with a *source-qualified* fictional dataset | Scenario scientific qualification need not depend on strict chronology; strict claim stays withheld/ambiguous, and all source/method/custody gates remain in force |
| AC07 | Missing/corrupt canonical minute, global NOT_ASSESSED source, fake IS-only localization | Source withheld and all economics blocked, independent of scenario path |
| AC08 | Unsupported path/tie, broken source-binding hash, altered revision, deficient T2 receipt/ACK, invalid UID/grant | Fail-closed `INVALID/WITHHELD` without partial economic release or result promotion |
| AC09 | Four lane sample adequacy and materiality exact boundaries; Q=0, Q=99/100, X/A=25% and just-over, R average around ±0.10 | Independent hand-computed oracle, no float-rounding advantage, no pool, no favorable-lane selection; *only after exact threshold owner acceptance* |
| AC10 | OOS trade outcomes changed while protected IS source/decisions fixed | Owner-allowlisted IS release bytes unchanged; OOS sealed and no outcome proxies |
| AC11 | Duplicate signal, two concurrent positions, unfinished crossing, early budget exhaustion | Full accounting or explicit invalid, no silent truncation/censorship/optimistic reset |
| AC12 | Old v1–v4 denied evidence offered for v2 verification | Rejected as old contract/custody; no retrospective promotion or copied receipts |
| AC13 | Reordered source manifest / switched path/profile / changed calculation budget | Deterministic identity contract detects mismatch, distinct input/result IDs, byte-identical rerun for identical inputs |
| AC14 | Sensitivity reference strict evidence absent, invalid or indeterminate | Strict status remains separate; only a proven separate strict claim is reportable, no inferred observational eligibility |
| AC15 | Split boundary signal, terminal OPEN after cutoff, entry/exit at split | IS cutoff and exclusive entry/exit semantics hold; no OOS used to label IS CLOSED |

04 must test the *specification* against these cases and identify missing counterexamples before ACCEPT. Stage 4 must implement tests and prove them later; passing current CI cannot substitute for this new proof.

## 10. Decision gates and immutable delivery sequence

1. **Stage 1 — Now authorised:** draft exactly this proposed contract and proposed ADR in one documentation-only PR; leave both non-operative. No change to v1 preregistration/source-controlled matrix, code, tests, execution or source.
2. **Stage 2 — Required:** independent 04 scientific review on exact PR HEAD and proposed file revisions, with ACCEPT/MODIFY and exact findings; return immutable accepted text to 00 for **explicit scientific-contract and numeric-threshold acceptance**.
3. **Stage 3 — Only after 00 acceptance:** ordinary documentation DoD/CI and FIN/merge, verify operative normative files as accepted on exact merge revision; v1 remains operative until these gates actually complete.
4. **Stage 4 — Separately authorised:** implement only necessary scenario-specific qualification/reporter identity and v2 admission changes under a new scope, with fictional tests, adversarial 04 review, CI and ordinary FIN. Strict ADR-011, strategy, data and confidentiality invariants persist.
5. **Stage 5 — After separate decision:** reproducible fictional scientific-readiness evidence, complete cohort and all fail-closed gates; independent 04 review and 00 handback.
6. **Stage 6 — Separate 00 decision only:** whether, which and how to run a new protected full 365-day or prospectively frozen shorter study. No existing V4 grant, output, release or selection can satisfy this.

**Current stage: 1; no automatic progression.** #308 OPEN/HOLD; all four historical roots unchanged; IS economics WITHHELD; OOS SEALED; T09b UNPROVEN_NOT_PASS; no Gate E, PAPER or live.

## 11. Open explicit decisions for 04 and 00

- Does the proposed conditional `Q_s` accurately preserve scientifically meaningful cohort completeness when path-dependent position occupancy changes `A_s` and `B_s`? What trace-level denominator proof is adequate?
- Are v1's `Q>=100`, `4X<=A` and `±0.10R` meaningful with changed `Q_s` and possible strong censor/expiry bias, or must owner accept distinct prospective numeric criteria? No threshold is silently approved.
- Does a strict observational companion remain a required *stored diagnostic* even when it is not a *scenario admission gate*, or should it be optional entirely for v2? Its independent observational authority and statuses must be preserved either way; protected runtime/custody changes require separate Stage 4 design.
- How will v2's distinct source-science/conditional-verifier/custody identities be implemented without changing accepted strict semantics, exposing sealed OOS or retroactively promoting v4? This is a future engineering question, not a Stage 1 permission.
