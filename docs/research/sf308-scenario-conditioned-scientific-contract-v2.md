# SF-308 — Scenario-conditioned scientific contract v2 (PROPOSED)

**Status:** PROPOSED / NON-OPERATIVE. **This document is not an approved scientific contract, executable matrix, study authorisation or economic-release gate.** Existing v1 and ADR-011 remain operative until explicit owner acceptance, documentation FIN, and separately authorised implementation.

**Work item:** [#308](https://github.com/harishkamathuk/signalforge/issues/308) · **Stage 1 authorisation:** [#7452166426](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7452166426) · **methodological direction:** [#7449074132](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7449074132) · **baseline:** `e88e8ad74f5ce5064b4a65cf3c4afc4b17acf695`.

**Companion proposed ADR:** [Scenario-conditioned versus strict historical execution qualification](../architecture/decisions/sf308-scenario-conditioned-vs-strict-historical-qualification-proposed.md).

## 1. Precise research estimand and epistemic scope

For each frozen scenario (s=(p,r)), where (p) is the **stipulated** intraminute path and (r) is the existing RAW execution-assumption profile, estimate the signed **gross modeled R** of the unchanged strategy over the prospectively frozen in-sample (IS) interval, conditional on deterministic replay of (p) and (r), using independently audited source bars and completed five-minute decisions. The estimand is **conditional on the stipulated model**, not actual historical execution.

The four distinct, mandatory and **non-pooled** populations are:

| Path `p` | Profile `r` | Meaning |
| --- | --- | --- |
| `BTC_OHLC_PATH_V1` | `REFERENCE_RAW` | O→H→L→C within each 1-minute bucket; reference RAW assumptions |
| `BTC_OLHC_PATH_V1` | `REFERENCE_RAW` | O→L→H→C within each 1-minute bucket; reference RAW assumptions |
| `BTC_OHLC_PATH_V1` | `ADVERSE_RAW` | OHLC path; adverse RAW assumptions |
| `BTC_OLHC_PATH_V1` | `ADVERSE_RAW` | OLHC path; adverse RAW assumptions |

Within each path all competing entry versus invalidation, entry versus expiry/cutoff, post-fill stop versus target and same-bucket entry/exit events must follow the existing **registered path interpolation/tie and lifecycle semantics**. The v2 contract proposes **no new discretionary fill, priority, stop, target, sizing, time or validity rule**. Any unsupported/undefined model event or absent required source bucket is a documented failure or exclusion under a predeclared reason, not inferred observed chronology.

**Fixed claim labels:** `SCENARIO_CONDITIONED`, `execution_valid=false`, `GROSS_MODELED_R_NOT_NET_PROFITABILITY`. These results cannot prove actual event order, achievable fills, observed profitability, execution readiness, fees/funding-adjusted expectancy, or a mathematical bound on actual returns. OHLC and OLHC are **not exhaustive possible paths**; comparing them alone does not establish real performance robustness.

Independent strict historical qualification uses unchanged ADR-011 `FAIL_CLOSED_V1` and its separately defined strict estimand. Complete independent strict eligibility is **proposed not to be mandatory** to qualify a *scenario-conditioned* estimate; strict E/I/? evidence must not be silently upgraded, ignored for observational claims or relabelled as genuine execution validation. Missing/indeterminate strict observations should be reported only in a confidentiality-safe independent reference/sensitivity assessment if independently available; absence of strict completion alone is not proposed to censor a modeled scenario-created opportunity.

## 2. Frozen research inputs and chronology

- Source: original audited SF-088 Delta India BTCUSD product 27 `generation-0001`, diagnostic/not execution-valid, with separately independently qualified source integrity, completeness, continuity and provenance. Existing original audited source/dataset fingerprints remain binding; no source substitution, repaired metadata, synthetic backfill, new bars, fabricated provenance or silent evidence promotion.
- Original UTC full source window: `[2025-10-30T00:00:00Z,2026-10-30T00:00:00Z)`; warmup `[2025-10-30,2025-10-31)`; frozen measured IS `[2025-10-31T00:00:00Z,2026-07-01T00:00:00Z)`; sealed OOS `[2026-07-01T00:00:00Z,2026-10-30T00:00:00Z)`. This draft does not authorise protected use of these or a shorter 90-day candidate. No outcome-driven window changes or selective reruns.
- Strategy `btc_momentum_baseline_v0`; only **completed five-minute candles** drive signals. Preserve the exact frozen strategy selection, indicators, signal formation, entry, invalidation, stop, target, position sizing, arming, expiry, lifecycle transitions, session policy and boundaries. 1-minute hypothetical paths resolve subsequent execution-model ordering only; they cannot alter completed-candle signal timestamps or peek at a future candle.
- Profile `REFERENCE_RAW` or `ADVERSE_RAW`, with the original tick/fill/slippage and price-mode definitions. No profile substitution or new cost assumption.
- Original source audit/dataset/derived-series identities, scenario rules/calculation versions, immutable manifests, strategy fingerprint and saved-byte identity must be checked against the frozen accepted inputs before any future qualification. This is a proposed **new scientific-contract identity** and must not masquerade as old v1 study results.
- Frozen SF-260 earliest 90-measured-day candidate is a prospective feasibility comparison, **not** an approved study, and must be precisely specified and authorised separately before protected execution. The 60-day prefix checked during V4 was diagnostic inspection of existing evidence, not a 90-day run.

## 3. IS population ledger — define before metrics

For each (s), independently compute at every completed-five-minute actionable decision boundary and reconstruct the one-minute scenario lifecycle without lookahead:

- `A_s` = **all IS-created opportunities** under the unchanged strategy and approved modeled path/profile, including opportunities that later expire, are rejected, are censored, have unresolved modeled outcomes or are CLOSED. Every qualifying creation is counted once by immutable opportunity identity.
- `B_s` = **blocked actionable decisions** that would otherwise be candidates but cannot create a distinct opportunity under the unchanged active-position/arming/lifecycle restrictions; disjoint from `A_s`. Define deduplication and blocked reasons; `A_s+B_s` reconciles the full actionable decision ledger, not all five-minute bars.
- `Q_s` = IS-created opportunities with a **scenario-qualified, fully source-supported, IS-contained CLOSED** lifecycle. Both modeled entry and modeled exit occur in permitted source buckets strictly **before** the IS/OOS split, with a deterministically reconstructed signed gross R. Does **not** require unrelated independent strict chronology; does require all scenario-specific validation.
- `X_s = A_s − Q_s` = all IS-created opportunities not included in the conditional closed-trade metric. This includes expiry, rejection, boundary-censored OPEN/ARMED, deterministic-but-not-CLOSED terminal states and any prospectively enumerated evidence/model failure categories. **Never drop an ambiguous model case from A_s.**
- `f_s = X_s/A_s` where `A_s>0`; otherwise **UNDEFINED**, never zero by default.

Enforce `A_s >= Q_s >= 0`, `A_s, B_s, Q_s, X_s` integer, `A_s = Q_s + X_s` and **disjoint** identity sets. The ledger must reconcile each `A_s` opportunity exactly once into categories `CLOSED`, `EXPIRED`, `REJECTED`, `OPEN` (right-censored), `ARMED` (right-censored), or named `UNRESOLVED/UNSUPPORTED/SOURCE_INCOMPLETE` when such states genuinely arise. A modeled ambiguity **under a declared complete path** should be resolved by its deterministic path rules; an unresolvable model event is **not** automatically a closed trade.

Reconcile `B_s` separately by immutable actionable decision identity and reasons. Record the full expected/observed completed-five-minute IS grid and each cohort's source-validated count; reject gaps, duplicates, overlaps or unexplained changes. If strategy opportunity creation is independent of (p,r), prove `A_s` equivalence across lanes; do not assume it merely because four counts match.

**Denominator distinction:** `Q_s` is *scenario-qualified IS-contained CLOSED*, NOT v1's independently strict-eligible CLOSED `Q`. All release fields, classification logic and contract version must distinguish them. The change in (Q) can change exclusions and average gross R, hence **requires fresh prospective thresholds and explicit 00 approval**.

## 4. Boundary censoring, missingness and bias control

- A signal is assigned to IS only using the unchanged completed-candle boundary rule; creation belongs to IS when the completed five-minute signal end is inside the frozen IS definition. No signal or entry is backdated using a later observed high/low.
- Modeled entry/exit bucket timestamps must be strictly earlier than the frozen IS/OOS split to qualify `Q_s`; later crossings are right-censored using only information available at/before the split. A pre-split OPEN or ARMED opportunity stays in `A_s`, contributes to `X_s`, never supplies post-split economics to IS.
- Declared-path events within a source bucket may use only that bucket's allowed OHLC under the registered causal reconstruction assumptions; no OOS candle, future indicator state or later liquidation can resolve an IS decision retroactively.
- All exclusions must be reason-labelled: expiry, rejection, cutoff, right censor, missing audited bucket, invalid source, unsupported lifecycle/policy, numeric failure, deterministic model uncertainty or other expressly registered reason. Distinguish **valid lifecycle exclusion** from **scientific INSUFFICIENCY/WITHHELD**. A material source gap must never be hidden by calling it a normal trade exclusion.
- Report selection sensitivity using `A_s`, `B_s`, `Q_s`, `X_s`, `f_s` and reason breakdown for each lane before any conditional expectancy. Low `Q_s` or high `f_s` must not create a misleading conclusion based on a cherry-picked closed subset.
- Do not pool four lanes, select only the best lane, change windows, thresholds or models after examining performance, or infer actual-price bounds from OHLC versus OLHC.

## 5. Mandatory independent admission gates

**G0 — authority:** new science contract not operative until exact document revision accepted by 04 and 00, documentation FIN completed, and separately authorised implementation and fictional readiness accepted. A protected computation requires its own 00 gate and fresh private grant, independent of this draft.

**G1 — original source science:** validate authentic source identity, independently audited one-minute bar provenance/continuity, source-quality window coverage and missing-data dispositions. T09b `UNPROVEN_NOT_PASS` remains scientifically unresolved; source integrity and completeness are mandatory even though strict chronology is proposed not to gate scenario-only inference. Essential UNKNOWN or incomplete IS source => WITHHELD, not imputed.

**G2 — deterministic strategy/path:** authenticated frozen completed-five-minute strategy, no-lookahead signal ledger, exactly registered OHLC/OLHC path policy and RAW profile, deterministic event ordering, unchanged risk/lifecycle and stable replay identities. Unsupported/undefined registered semantics or mismatch => INVALID/WITHHELD as specified, never assume a fill.

**G3 — full scenario-ledger coverage:** each IS opportunity counted once and all `A_s`, `B_s`, `Q_s`, `X_s`, lifecycle/censoring and missingness reconciled with expected/observed grids. Model cases must not disappear merely because a strict run cannot classify them. Unresolved coverage, unknown denominators, selective deletion or source gaps => WITHHELD/INVALID before economics.

**G4 — independent verification and custody:** source-bound canonical v2-style evidence and versioned v2 research contract identity; save then detach and verify exact saved bytes/hashes, manifests, source/profiles, one-minute trace/ledger and four independent lane identities; T2 worker receipt, parent ACK, exclusive 0700/0600 authenticated custody, resource/host attestation, non-overwrite and no partial promotion. Existing accepted capability does not prove a future authentic v2 output.

**G5 — independently strict *reference*, separately:** ADR-011 strict producer and E/I/? classifications remain preserved as separate observational/research sensitivity evidence when produced; failure of independent strict eligibility alone does not propose to veto G1–G4 *conditional-path* qualification. It **continues** to veto observational or execution-valid claims. This distinction must be explicit at verifier input, report field and user-facing language, with no fallback from unavailable strict to `strict_pass=true`.

**G6 — confidentiality and owner release:** default IS modeled economics WITHHELD, OOS SEALED. No raw outcomes, trade tape, source masks, OOS-derived proxies or partial summaries on any failure. Only separately authenticated owner grant for IS publication after independently verified full-result admission; no automatic economic release from passing G1–G5. OOS is never exposed or used for qualification/selection absent its separate later decision. Protect all four v1–v4 original roots.

## 6. Proposed scientific classifications and thresholds — owner disposition REQUIRED

Enforce precedence: **INVALID** if corrupted/mismatched identity, computation, custody or contradictory records; **WITHHELD** if essential authentic IS source, full scientific/ledger coverage, independent scenario verification or release prerequisites are unknown/incomplete; **INCONCLUSIVE** if qualified science but inadequate cohort/materiality evidence; **POSITIVE/NEGATIVE** only if all four qualified, non-pooled lanes satisfy the same preregistered direction and materiality. A qualified scenario never becomes execution-valid.

**Threshold proposal for scientific review, not approved for v2:** preserve numeric candidate v1 values *only if explicitly reaccepted for `Q_s` and `f_s`*:
1. Every lane `A_s>0`, `Q_s>=100`, `f_s<=0.25` (exact comparison `4X_s<=A_s`), otherwise INCONCLUSIVE, provided no earlier INVALID/WITHHELD.
2. For all four lane totals `R_s = sum(signed gross modeled R for Q_s)`, POSITIVE only if each `R_s >= +0.10*Q_s`; NEGATIVE only if each `R_s <= -0.10*Q_s`; mixed signs, weaker magnitudes, undefined totals or marginal ambiguity => INCONCLUSIVE.
3. Compare unrounded exact numeric totals, not displayed averages. Require signed-R finite domain and reproducible deterministic precision. Report path sensitivity and RAW sensitivity, neither pooled nor used to pick a winner.
4. Do not treat minimum 100 as statistically powered evidence, 25% as scientifically calibrated censor tolerance, or ±0.10R as proof of realistic costs. **04 must explicitly judge** sample adequacy and censoring/selection assumptions; **00 must explicitly ACCEPT/MODIFY/REJECT** the proposed threshold regime before any operative v2 implementation. No implicit default or inherited acceptance.

**Scientific caveat:** even if Q_s>=100, serial dependence, overlapping opportunities, censoring and uncertain generalisability remain; report effective independent information and limitations rather than claim calibrated confidence or statistical significance without prospectively accepted method.

## 7. Migration and no retrospective qualification

- Versioned v2 scenario-conditioned data/contract/calculation identities must be distinct from v1 and from independently strict historical qualification. The exact migration mechanics/implementation interface need a **separate authorised IMP**, and must not edit current runtime-consumed source matrix under Stage 1.
- V1–V4 protected historical attempt roots, grants, staged files, verifier decisions, custody and operator diagnostics remain frozen and **must not be reinterpreted, recertified, rewritten, backfilled or replayed under v2**. Their existing WITHHELD outcomes remain facts.
- Historical protected v4 diagnostic first withholding was `STRICT_COVERAGE_INCOMPLETE_WITHHOLD`, with strict stop reason `entry_vs_invalidation`, at operator-reported tier. This motivates prospective research design, **not** retroactive claims of v2 or T09b success.
- No 365-day or frozen 90-day execution/release authority arises from a documentation PR, scientific acceptance, code merge or fictional readiness alone.

## 8. Falsifiable acceptance criteria — required independent 04 review

All test fixtures below are fictional, deterministic, causally timestamped, source-identity isolated and must never access protected authentic results:

| ID | Falsifiable requirement |
| --- | --- |
| AC01 | Every scenario has distinct registered path/profile, versioned run/manifests, `SCENARIO_CONDITIONED` and `execution_valid=false`; malformed or switched identity rejected. |
| AC02 | Synthetic candle touching both entry and invalidation gives explicitly different permissible OHLC/OLHC outcomes where order warrants; inability of ADR-011 to identify actual order cannot itself veto qualified conditional replay. |
| AC03 | Synthetic both stop and target within a candle follows each path's registered order and preserves existing stop/target lifecycle/risk; no invented chronology claim. |
| AC04 | Same-candle entry/exit, expiry/session/strategy cutoff, gap/missing bucket and multiple-action cases resolve deterministically under existing rules or fail closed with **named** cause; no silent priority or success default. |
| AC05 | Completed 5-minute signal cannot inspect future 1-minute events; altering post-signal future bars cannot change earlier signal/eligibility/creation evidence. |
| AC06 | Each lane's complete `A_s+B_s` action ledger and `A_s=Q_s+X_s` terminal ledger reconcile exactly, including blocked, expired, rejected, unresolved and right-censored events; duplication/omission triggers denial. |
| AC07 | IS/OOS boundary fixtures censor pre-split OPEN/ARMED and post-split exits while leaving original IS population; modifying OOS values cannot affect released IS result or acceptance. |
| AC08 | Missing authentic-source qualification, invalid source gap, unverifiable manifest/identity, non-replayable scenario or lost saved-byte/T2 custody => WITHHELD/INVALID with **no partial economic release**; independent strict missing does not waive source checks. |
| AC09 | Independent strict fail-closed remains unchanged for observational execution; simulated paths never cause a strict `PASS`, `execution_valid=true` or promotion to observed fills. |
| AC10 | Four distinct scenarios and both RAW profiles required; missing one, pooled counts, best-lane selection, inconsistent cohort identities or non-preregistered window produces no positive/negative finding. |
| AC11 | Boundary test cases for `A_s=0`, `Q_s=99/100`, `4X_s>A_s` versus equal, signed total R just below/exactly/above ±0.10×Q_s, undefined mean, mixed lanes and nonfinite R follow owner-accepted precedence **only after separate threshold approval**. |
| AC12 | Unsupported 90-day candidate, an old v1–v4 grant, expired/mismatched revision or absent specific owner disclosure authority cannot produce a protected release; OOS SEALED; immutable roots untouched. |
| AC13 | Fictional verifier inspects authentic-like evidence only at fictional tier; no v1–v4 actual protected bytes or previously withheld economics are admitted under v2. |
| AC14 | Every claimed acceptance has exact source revision, approved scientific-contract identity, hashes, independent reviewer decision and finite resource bound; CI success alone is insufficient scientific acceptance. |

**Review questions requiring explicit disposition:** Are `A_s` and `B_s` truly invariant across path/profile given frozen lifecycle constraints? Is `Q_s` the correct denominator for conditional R while displaying `A_s` for selection risk? Is a 25% exclusion cap still meaningful when path-conditioned lifecycle changes `Q_s`? Does `Q_s>=100` offer adequate information after dependence and censoring? Are all supported intraminute event ties specified by existing versioned rules without adding implementation semantics? If not, 04 must return MODIFY with exact required text, not silently make assumptions.

## 9. Delivery sequence and release restrictions

1. **Current authorised Stage 1:** precisely this proposed document and proposed ADR in one documentation-only PR. No implementation or merge.
2. 04 independently reviews exact immutable PR HEAD and scientific content; 00 separately explicitly accepts exact scientific contract, thresholds and scientific caveats.
3. Only then ordinary documentation FIN/merge, with source-controlled operative status updated under appropriate authorisation and verified postmerge.
4. Separate owner-approved minimal qualification/reporting IMP followed by adversarial 04 review and normal FIN; no legacy root rewriting.
5. Fictional science/custody/readiness verification and evidence to 00.
6. Distinct owner decision to authorise or defer a frozen 90-day or 365-day protected study, new authenticated grant and confidential release gate. **No automatic authorisation** from earlier stages.

**Until separately completed:** #308 OPEN/HOLD; V1 operative; T09b `UNPROVEN_NOT_PASS`; IS economics WITHHELD; OOS SEALED; no Gate E, PAPER or live authority.
