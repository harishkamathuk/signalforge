# SF-308 — Scenario-conditioned scientific contract v2 (PROPOSED)

**Scientific adoption status:** ACCEPTED PROSPECTIVELY by [00 owner #7457882794](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7457882794), independently scientifically ACCEPTED at exact original scientific content by [04 review #6210826931](https://github.com/harishkamathuk/signalforge/pull/326#pullrequestreview-6210826931). **Runtime status: NON-OPERATIVE** until separately authorised Stage 4 qualification/reporting implementation. This accepted scientific specification is **not** an executable study matrix, owner grant, actual source validation, protected computation permit or economic-release gate. Existing v1 runtime requirements and ADR-011 remain unchanged. The historical title '(PROPOSED)' preserves the draft provenance and does not supersede these linked adoption decisions.

**Work item:** [#308](https://github.com/harishkamathuk/signalforge/issues/308) · **Stage 1 authorisation:** [#7452166426](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7452166426) · **methodological direction:** [#7449074132](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7449074132) · **baseline:** `e88e8ad74f5ce5064b4a65cf3c4afc4b17acf695`.

**Companion proposed ADR:** [Scenario-conditioned versus strict historical execution qualification](../architecture/decisions/sf308-scenario-conditioned-vs-strict-historical-qualification-proposed.md).

## 1. Precise research estimand and epistemic scope

For each frozen scenario (s=(p,r)), where (p) is the **stipulated** intraminute path and (r) is the existing RAW execution-assumption profile, estimate the **conditional mean signed gross modeled R** over the scenario-qualified IS-contained CLOSED cohort `Q_s`: `μ_s = R_s/Q_s`, where `R_s` is the exact signed gross-modeled-R sum over `Q_s` and `μ_s` is UNDEFINED when `Q_s=0`. The unchanged strategy is replayed over the prospectively frozen in-sample (IS) interval under stipulated `p` and `r` with independently audited source bars and completed five-minute decisions. Report `A_s` and all exclusions alongside `μ_s` to reveal conditional selection. This estimand is **conditional on the stipulated model and CLOSED cohort**, not actual historical execution.

The four distinct, mandatory and **non-pooled** populations are:

| Path `p` | Profile `r` | Meaning |
| --- | --- | --- |
| `BTC_OHLC_PATH_V1` | `REFERENCE_RAW` | O→H→L→C within each 1-minute bucket; reference RAW assumptions |
| `BTC_OLHC_PATH_V1` | `REFERENCE_RAW` | O→L→H→C within each 1-minute bucket; reference RAW assumptions |
| `BTC_OHLC_PATH_V1` | `ADVERSE_RAW` | OHLC path; adverse RAW assumptions |
| `BTC_OLHC_PATH_V1` | `ADVERSE_RAW` | OLHC path; adverse RAW assumptions |

Within each path competing entry versus invalidation, entry versus expiry/cutoff, post-fill stop versus target and same-bucket entry/exit events must follow exactly the **existing registered `BTC_OHLC_PATH_V1` or `BTC_OLHC_PATH_V1` path rules**, including their already registered interpolation/tie handling and unchanged lifecycle semantics. The v2 contract proposes **no new discretionary fill, event priority, tie-break, stop, target, sizing, time or validity rule**. An unsupported or contradictory model transition, unresolved ordering/tie under those existing rules, nondeterministic replay, or absent essential source bucket is a **scientific admission failure (WITHHELD/INVALID)**, never an ordinary `X_s` exclusion or invented observed chronology. Preserve the attempted opportunity in protected diagnostic accounting without partial economic reporting.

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

- `A_s` = **all IS-created opportunities** under the unchanged strategy and scenario `s`, including valid lifecycle opportunities that later expire, are rejected, are censored or are CLOSED. Count each attempted creation exactly once by immutable opportunity identity. Unsupported or source-incomplete attempted creations remain in protected audit but **prevent qualification**; they cannot be dropped or treated as ordinary exclusions to admit a selected closed subset.
- `B_s` = **blocked actionable decisions** that would otherwise be candidates but cannot create a distinct opportunity under the unchanged active-position/arming/lifecycle restrictions; disjoint from `A_s`. Define deduplication and blocked reasons; `A_s+B_s` reconciles the full actionable decision ledger, not all five-minute bars.
- `Q_s` = IS-created opportunities with a **scenario-qualified, fully source-supported, IS-contained CLOSED** lifecycle. Both modeled entry and modeled exit occur in permitted source buckets strictly **before** the IS/OOS split, with a deterministically reconstructed signed gross R. Does **not** require unrelated independent strict chronology; does require all scenario-specific validation.
- `X_s = A_s − Q_s` = valid, fully modeled IS-created opportunities that are **not** scenario-qualified IS-contained CLOSED: legitimate EXPIRED, REJECTED, and boundary-censored OPEN/ARMED lifecycle outcomes. **Only after G1–G3 pass** may `X_s` and its exclusion cap be used for screening. Unsupported model ordering, invalid transitions, missing essential source, unknown population or non-replayability are **gate failures**, not permissible routine `X_s` exclusions; retain attempted cases in protected audit and WITHHOLD/INVALIDATE the lane without partial economics.
- `f_s = X_s/A_s` where `A_s>0`; otherwise **UNDEFINED**, never zero by default.

Enforce `A_s >= Q_s >= 0`, `A_s, B_s, Q_s, X_s` integer, `A_s = Q_s + X_s` and **disjoint** identity sets. For a scientifically admissible lane, reconcile each `A_s` exactly once into valid lifecycle categories `CLOSED`, `EXPIRED`, `REJECTED`, `OPEN` (right-censored) or `ARMED` (right-censored). Maintain separate protected **admission-failure** registers for `UNRESOLVED/UNSUPPORTED/SOURCE_INCOMPLETE` attempts; their presence fails G1–G3 and cannot be absorbed into the valid `X_s` denominator. A registered path resolves its supported ordering cases deterministically; any remaining unsupported tie/transition fails closed under existing rules and is **not** an ordinary lifecycle state.

Reconcile `B_s` separately by immutable actionable decision identity and reasons. Record the full expected/observed completed-five-minute IS grid and each cohort's source-validated count; reject gaps, duplicates, overlaps or unexplained changes. **Do not require invariant `A_s` or `B_s` across scenarios**: the unchanged one-active-opportunity lifecycle may close or keep an opportunity active at different assumed prices/times, changing later creation or blocking decisions. For each lane, identify created and blocked decision IDs, reconcile them to its own decision stream and produce an identity-level cross-lane membership difference report (created-in-one/blocked-in-another, with deterministic lifecycle cause). Identical counts do not imply identical members; differing members do not imply changed strategy rules.

**Denominator distinction:** `Q_s` is *scenario-qualified IS-contained CLOSED*, NOT v1's independently strict-eligible CLOSED `Q`. All release fields, classification logic and contract version must distinguish them. The change in `Q` can change exclusions and average gross R; explicit prospective threshold approval was granted by [00 #7457882794](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7457882794), without any runtime activation.

## 4. Boundary censoring, missingness and bias control

- A completed-five-minute signal belongs to IS under the **exact existing boundary rule** `signal_end <= IS/OOS split` (with the original lower IS bound and valid completed-candle chronology). In particular, a five-minute signal ending **exactly at the split belongs to IS**; do not change `<=` to `<` or move it into OOS. Subsequent scenario entry/exit source-bucket starts must still be **strictly `< split`** to count in `Q_s`; a boundary signal that cannot enter/exit pre-split remains in the fully reconciled IS population and is censored by the unchanged rules. No signal or entry is backdated using later observed high/low.
- Modeled entry/exit bucket timestamps must be strictly earlier than the frozen IS/OOS split to qualify `Q_s`; later crossings are right-censored using only information available at/before the split. A pre-split OPEN or ARMED opportunity stays in `A_s`, contributes to `X_s`, never supplies post-split economics to IS.
- Declared-path events within a source bucket may use only that bucket's allowed OHLC under the registered causal reconstruction assumptions; no OOS candle, future indicator state or later liquidation can resolve an IS decision retroactively.
- **Ordinary `X_s` exclusions are restricted to valid, source-supported modeled lifecycle dispositions:** EXPIRED, REJECTED, or cutoff/boundary-censored OPEN/ARMED, with existing reasons retained. Separately record missing audited bucket, invalid source, unsupported lifecycle/tie/order, nonfinite arithmetic, non-reproducible model and unreconciled populations as **scientific admission failures** triggering G1–G3 WITHHELD/INVALID, not as trades counted under the 25% ordinary exclusion allowance. Keep failed attempted-event evidence private for audit and release no partial economic metrics.
- Report selection sensitivity using `A_s`, `B_s`, `Q_s`, `X_s`, `f_s` and reason breakdown for each lane before any conditional expectancy. Low `Q_s` or high `f_s` must not create a misleading conclusion based on a cherry-picked closed subset.
- Do not pool four lanes, select only the best lane, change windows, thresholds or models after examining performance, or infer actual-price bounds from OHLC versus OLHC.

## 5. Mandatory independent admission gates

**G0 — authority:** new science contract not operative until exact document revision accepted by 04 and 00, documentation FIN completed, and separately authorised implementation and fictional readiness accepted. A protected computation requires its own 00 gate and fresh private grant, independent of this draft.

**G1 — original source science:** validate authentic source identity, independently audited one-minute bar provenance/continuity, source-quality window coverage and missing-data dispositions. T09b `UNPROVEN_NOT_PASS` remains scientifically unresolved; source integrity and completeness are mandatory even though strict chronology is proposed not to gate scenario-only inference. Essential UNKNOWN or incomplete IS source => WITHHELD, not imputed.

**G2 — deterministic strategy/path:** authenticated frozen completed-five-minute strategy, no-lookahead signal ledger, exactly registered OHLC/OLHC path policy and RAW profile, deterministic event ordering, unchanged risk/lifecycle and stable replay identities. Unsupported/undefined registered semantics or mismatch => INVALID/WITHHELD as specified, never assume a fill.

**G3 — full scenario-ledger coverage:** each IS opportunity counted once and all `A_s`, `B_s`, `Q_s`, `X_s`, lifecycle/censoring and missingness reconciled with expected/observed grids. Model cases must not disappear merely because a strict run cannot classify them. Unresolved coverage, unknown denominators, selective deletion or source gaps => WITHHELD/INVALID before economics.

**G4 — independent verification and custody:** source-bound canonical v2-style evidence and versioned v2 research contract identity; save then detach and verify exact saved bytes/hashes, manifests, source/profiles, one-minute trace/ledger and four independent lane identities; T2 worker receipt, parent ACK, exclusive 0700/0600 authenticated custody, resource/host attestation, non-overwrite and no partial promotion. Existing accepted capability does not prove a future authentic v2 output.

**G5 — independently strict *reference*, separately:** ADR-011 strict producer and E/I/? classifications remain preserved as separate observational/research sensitivity evidence when produced; failure of independent strict eligibility alone does not propose to veto G1–G4 *conditional-path* qualification. It **continues** to veto observational or execution-valid claims. This distinction must be explicit at verifier input, report field and user-facing language, with no fallback from unavailable strict to `strict_pass=true`.

**G6 — confidentiality and separate owner economic release:** G1–G5 determine **scientific qualification** independently of the recipient's right to see economics. A privately scientifically qualified result may remain **economically WITHHELD** until a distinct authenticated 00 disclosure decision/grant passes. Scientific `QUALIFIED` is never itself permission to publish, and absent disclosure approval is not a scientific failure or `INCONCLUSIVE` classification. No raw outcomes, trade tape, source masks, OOS-derived proxies or partial summaries on a failed gate. OOS remains SEALED, with separately admissible OOS source/integrity checks allowed to deny report availability at the protected gate without leaking OOS economic information. Only approved coarse authenticated operator status may be emitted on denial. Protect all four v1–v4 original roots.

**Standing LOCAL inspection reconciliation:** Owner decision [#357 / 7636000049](https://github.com/harishkamathuk/signalforge/issues/357#issuecomment-7636000049)
supplies distinct standing authority for bounded owner-private IS projection,
persistence and ordinary inspection under the versioned SF-335 successor
contract. Scientific qualification is still mandatory; it is not itself access
authority. This standing decision supplies that private-local access authority
without renewing the consumed G6 aggregate release. G6 formal protected release,
external publication, OOS quarantine and producer/verifier execution conditions
remain unchanged. AC08's no-partial-release/source-integrity rules remain;
its absent-authority condition is satisfied only for this standing private IS
inspection scope, not formal release. AC12's old/expired execution or release
grants remain unusable; ordinary artifact viewing uses the standing contract,
not an old grant or a protected attempt. No additional economics/population or
strategy semantics follow from this reconciliation.


## 6. Scientifically accepted prospective classifications and descriptive thresholds — runtime non-operative

**Scientific classification precedence (private; independently from disclosure):** **INVALID** for corrupted/mismatched identity, contradictory calculation/custody or unreconciled fundamental records; **WITHHELD** for essential authentic source, deterministic modeled path, scientific-ledger completeness or verification that is unavailable/incomplete; **INCONCLUSIVE** for scientifically qualified but insufficient descriptive screen/mixed magnitude; **POSITIVE/NEGATIVE** only when all four science-qualified non-pooled lanes meet prospective same-direction thresholds. Economic **DISCLOSURE_WITHHELD** is a separate release-gate outcome, not evidence of scientific failure. Scientific qualification never becomes execution-valid and does not authorise a public or owner-readable economic result.

**Accepted prospective descriptive screening criteria — not statistical inference:** 00 explicitly accepted the numerical criteria for scenario-specific `Q_s`, `f_s` and mean `μ_s` under [#7457882794](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7457882794). These screens classify conditional modeled evidence, not a hypothesis-test p-value, calibrated confidence interval or proof of executable advantage, and remain runtime-non-operative until separately authorised implementation:
1. Every lane `A_s>0`, `Q_s>=100`, `f_s<=0.25` (exact comparison `4X_s<=A_s`), otherwise INCONCLUSIVE, provided no earlier INVALID/WITHHELD.
2. For all four lane totals `R_s = sum(signed gross modeled R for Q_s)`, POSITIVE only if each `R_s >= +0.10*Q_s`; NEGATIVE only if each `R_s <= -0.10*Q_s`; mixed signs, weaker magnitudes, undefined totals or marginal ambiguity => INCONCLUSIVE.
3. Compare unrounded exact numeric totals, not displayed averages. Require signed-R finite domain and reproducible deterministic precision. Report path sensitivity and RAW sensitivity, neither pooled nor used to pick a winner.
4. Retain minimum 100, 25% and ±0.10R as **owner-accepted prospective descriptive screens**, not statistically powered tests, calibrated censoring tolerance, or achievable net-profitability evidence. **04 independently reviewed** selection/dependence/interpretability; **00 expressly ACCEPTED** these criteria in #7457882794. Their prospective scientific acceptance does not waive separate Stage 4 implementation, fictional-readiness or protected-study gates.

**Scientific caveat:** even if `Q_s>=100`, serial dependence, overlapping opportunities, censoring and uncertain generalisability remain material limitations. Disclose these limitations qualitatively; **no mandatory calculation of undefined “effective independent information”** and no claims of statistical significance, calibrated confidence, inferential power or actual-performance bounds are authorised.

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
| AC04 | Same-candle entry/exit, expiry/session/strategy cutoff and multiple-action cases follow **exact registered `BTC_OHLC_PATH_V1` / `BTC_OLHC_PATH_V1` rules** or fail closed with named unsupported-order/tie cause; missing essential bucket or unsupported transition causes SCIENCE WITHHELD/INVALID rather than ordinary `X_s` exclusion. No new priority/tie semantics or silent success. |
| AC05 | Completed 5-minute signal cannot inspect future 1-minute events; altering post-signal future bars cannot change earlier signal/eligibility/creation evidence. |
| AC06 | For each scientifically complete lane, identity-level `A_s+B_s` actionable decisions and `A_s=Q_s+X_s` valid lifecycle outcomes reconcile exactly. Cross-lane fixtures may have different `A_s/B_s` membership because unchanged one-active-opportunity lifecycles differ; explain every created-vs-blocked decision ID change. Unsupported/source-incomplete attempts remain private admission failures, not ordinary `X_s`; duplication/omission triggers denial. |
| AC07 | Exact split fixture proves completed-five-minute `signal_end == split` is IS (`<= split`), but entry/exit 1-minute bucket starts `== split` are **not** IS-contained (`< split` required); pre-split OPEN/ARMED and exits after split are censored without OOS economics. For identical admitted IS and **separately admissible** alternative OOS, authenticated released IS economic content and IS selection are byte-identical. A deliberately **invalid OOS source/integrity** fails closed on report availability, leaks no partial IS/OOS economics, and emits only approved coarse authenticated operator status; do not demand acceptance invariance for invalid OOS. |
| AC08 | Missing authentic-source qualification, essential IS/OOS source-integrity violation, unverifiable manifest/identity, unsupported ordering/tie, non-replayable scenario or lost saved-byte/T2 custody => fail closed WITHHELD/INVALID with **no partial economic release**. Missing independent strict coverage alone does not waive any source checks or prevent scientifically valid *conditional* research; a scientifically qualified private result remains economically WITHHELD without a distinct owner release. |
| AC09 | Independent strict fail-closed remains unchanged for observational execution; simulated paths never cause a strict `PASS`, `execution_valid=true` or promotion to observed fills. |
| AC10 | Four distinct scenarios and both RAW profiles required; missing one, pooled counts, best-lane selection, inconsistent cohort identities or non-preregistered window produces no positive/negative finding. |
| AC11 | Boundary test cases for `A_s=0`, `Q_s=99/100`, `4X_s>A_s` versus equal, signed total R just below/exactly/above ±0.10×Q_s, undefined mean, mixed lanes and nonfinite R follow the owner-accepted descriptive screening precedence in Section 6 (00 approval: #7457882794). |
| AC12 | Unsupported 90-day candidate, an old v1–v4 grant, expired/mismatched revision or absent specific owner disclosure authority cannot produce a protected release; OOS SEALED; immutable roots untouched. |
| AC13 | Fictional verifier inspects authentic-like evidence only at fictional tier; no v1–v4 actual protected bytes or previously withheld economics are admitted under v2. |
| AC14 | Every claimed acceptance has exact source revision, approved scientific-contract identity, hashes, independent reviewer decision and finite resource bound; CI success alone is insufficient scientific acceptance. |

**Review questions requiring explicit disposition:** Are the scenario-specific `A_s/B_s` lifecycle-driven membership differences fully explained at identity level? Is the primary conditional mean `μ_s=R_s/Q_s` suitable when `A_s` and excluded life cycles disclose selection? Is the 25% exclusion cap meaningful given scenario-dependent `Q_s`? Does proposed `Q_s>=100` provide an interpretable **descriptive screen** despite dependence/censoring? Are all intraminute ties resolved under **existing** registered rules or withheld on unsupported cases? Are admissible-OOS invariance and invalid-OOS denial both explicit? If not, 04 must return MODIFY with exact text, not silently add semantics.

## 9. Delivery sequence and release restrictions

1. **Stage 1 completed:** one scoped documentation-only PR containing this scientific contract and ADR. Scientific adoption accepted by 00, subject to repository documentation FIN.
2. **Stage 2 completed:** 04 independent scientific ACCEPT and 00 exact-revision contract, thresholds and caveats acceptance recorded in GitHub.
3. **Stage 3 current:** ordinary documentation FIN/merge after all branch protection, CI, independent reviewer and repository DoD gates; verify source-controlled adoption-status-only edits did not alter approved science, then verify postmerge.
4. Separate owner-approved minimal qualification/reporting IMP followed by adversarial 04 review and normal FIN; no legacy root rewriting.
5. Fictional science/custody/readiness verification and evidence to 00.
6. Distinct owner decision to authorise or defer the **365-day protected historical study**, a new authenticated grant and confidential release gate. The prior frozen 90-day alternative is **deferred/out of current scope** under [00 priority #7458090322](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7458090322); revisit only if a future optimised 365-day attempt fails and 00 separately decides. Historical references to the old candidate remain provenance, not execution authorisation. **No automatic authorisation** from earlier stages.

**Until separately completed:** #308 OPEN/HOLD; **v1 runtime controls remain operative pending separately authorised implementation**; T09b `UNPROVEN_NOT_PASS`; IS economics WITHHELD; OOS SEALED; no Gate E, PAPER or live authority.
