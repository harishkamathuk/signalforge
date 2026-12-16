# SF-308 — Stage 6 protected-v2 integration contract (implementation candidate)

**Status:** DRAFT / NOT OPERATIVE / NO AUTHENTIC SOURCE OR STUDY PERMIT.
**Issue:** [#308](https://github.com/harishkamathuk/signalforge/issues/308)
**PR:** [#328](https://github.com/harishkamathuk/signalforge/pull/328)
**Owner design + IMP authority:** [#7472380366](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7472380366)
**Independent scientific specification ACCEPT:** [#7472264587](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7472264587)
**Operative scientific specification (unchanged):** [original REC #7466910261](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7466910261) as amended by [S6-M1 #7467258142](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7467258142) and the accepted scenario-conditioned contract v2. This file is an implementation mapping, **not an independent methodological or economic authority**.

## Frozen study

- One original diagnostic SF-088 Delta Exchange India `DELTA:BTCUSD` product 27, `generation-0001`, `SF308_HISTORICAL_V1`. Protected source audited and authenticated separately; constructed canonical zero-defect counters are not an independent original-raw audit. T09b remains `UNPROVEN_NOT_PASS`.
- Source UTC `[2025-10-30,2026-10-30)`; warm-up `[2025-10-30,2025-10-31)`; IS `[2025-10-31,2026-07-01)`; OOS `[2026-07-01,2026-10-30)` SEALED. Strict half-open minute buckets; IS signal ending at split belongs to IS, qualifying entry/exit minute starts strictly before split.
- Strategy `btc_momentum_baseline_v0 / 0.1.0-experimental`, completed 5m decisions, registered OHLC/OLHC × REFERENCE_RAW/ADVERSE_RAW, unchanged existing lifecycle, tick/slippage, cutoffs, stop/target, risk and strategy semantics. No fictional event path is an observed fill.
- Per-lane complete independently source-derived actionable D and full registered minute replay; `A_s+B_s=D_s`, `A_s=Q_s+X_s`, disjoint identity, exact causal blockers/censoring. Invalid/source-incomplete attempts must fail scientific admission, not be counted in ordinary X.
- Exact descriptive screens only AFTER science gates: all `A_s>0`, `Q_s>=100`, `4X_s<=A_s`, and all-four `R_s>=+0.10 Q_s` or all-four `R_s<=-0.10 Q_s`; INVALID > WITHHELD > INCONCLUSIVE/directional. Always separate private scientific result from later authenticated IS economic disclosure. Strict ADR-011 UNKNOWN != PASS. OOS SEALED.

## New isolated contracts and authority separation

| Phase | Program contract | Required owner authority | Economic release |
| --- | --- | --- | --- |
| Historical guarded producer | `scripts/sf308_protected_v2_operator.py` / `sf308-protected-v2-execution-grant-v1` | **Future** fresh, exact-revision/matrix/study/UID/one-lane permit; currently hard-disabled | WITHHELD |
| Detached source replay | `scripts/sf308_protected_v2_verifier.py` / `sf308-protected-detached-verification-permit-v1` | **Future** distinct one-use named-set and exact producer/verifier-revision permit; currently hard-disabled | WITHHELD |
| Source replay attestation | `sf308-protected-source-replay-attestation-v1`; source-bound comparison of original audited 1m bars, decision oracle, registered event model, original saved artifacts and source/strict companions | Only following actual independently permissioned verifier success | WITHHELD |
| All-four saved-byte check | Source-read-free private receipt/parent ACK/per-set attestation equality and non-pooled causal cohorts; requires four distinct verified sets | Separate prospective scientific/admission gate; no original source reread | WITHHELD |
| IS economic disclosure | Separate later 00 authenticated owner-only decision and release adapter | None exists under Stage 6 IMP | WITHHELD |

The `sf308_protected_v2_authority` module validates identity, action, finite time, owner UID and conditional separate maximum 3600s hard CPU/5400s wall/3GiB RAM/0 swap/64 tasks/4GiB AS/512MiB file resources. Actual execution and verifier limits are **independent ceilings requiring a new explicit 00 real-study decision**, not entitlements conferred by this PR. Worker and verifier must each independently inspect actual cgroup/RLIMIT controls before opening original source. Resource telemetry, phase progress and active/inactive scopes are private non-economic evidence; a timeout/crash consumes its permit and denies further source access, automatic retries, partial scientific qualification and economics. Historical first attempt ~19m28s and peak memory ~2864/3072MiB (93.2%) do NOT prove sufficiency of these maxima; small fictional latency does not predict authentic-year completion. Sequential four-worker plus four-verifier wall caps could be up to 12h excluding bounded cleanup, not a runtime forecast.

The prior `sf296`/v4 `sf308_guarded_diagnostic` implementation, receipt, original protected roots v1–v4 and original strict ADR-011 verifier remain untouched. Only Stage 6 isolated modules and fictional test files are involved. **Do not set `PROTECTED_EXECUTION_DECISION`, `PROTECTED_VERIFY_DECISION`, owner revision/matrix pins, grant files or original source paths as part of this IMP.** No protected computation or real permit is authorised.

## Verification and acceptance map

- **S6-AC01:** Frozen original SF-088 first-/second-pass identity and audit lineage, four digests; invalid generation, missing raw audit, substituted source or unqualified essential source fail closed. The historic source loader is never invoked during tests.
- **S6-AC02/03:** Shared completed-five-minute oracle and registered one-minute full event replay. Tested in accepted Stage 4 fictional M1/F1/F1-R1/F2 and new independent historical adapter source-binding negatives; no changed strategy, lookahead or synthetic historical promotion.
- **S6-AC04/05:** Mandatory independently authenticated original strict reference with legitimate UNKNOWN not an observational PASS; full source-quality IS checks, created/blocked ledger, cross-lane causality, censoring and failed-attempt exclusion. Stage 4 accepted negatives reused where implementation semantics unchanged.
- **S6-AC06:** New source-lineage-attached worker receipt and independently parent-committed no-overwrite ACK; 0700/0600 private custody; no legacy mixed-version promotion, no failed/staged active-scope admission.
- **S6-AC07:** Distinct source-replaying verifier scope, source replay attestation and source-read-free combined four-set validation; never rely on worker self-asserted replay success or infer observational execution.
- **S6-AC08:** Disabled protected original-source and verifier entry points; new grants require future fresh owner decision, exact producing/verifying revisions, source/matrix/study/UID and one-use atomic consumption.
- **S6-AC09:** Reuse accepted exact decimal four-set classification/cutoff tests; no change to approved threshold or precedence; never emit R or economics in operator status.
- **S6-AC10:** Real-host/long-year resource feasibility, on-host proof/telemetry, source quality, science qualification and 00 permits are POST-IMP/POST-FIN owner gates, not fictional test claims.
- **S6-M1 N01–N09:** Fictional missing/expired/revoked/mismatched/foreign/replayed permits; verify-only action refusing worker/disclosure; source/nonce/scope/matrix/revision substitutions; forged/absent receipt/ACK and strict companion; crash/resource timeout permanent consumed state; forged attestation/missing lane; all-four check forbids original source reads. No authentic data in tests.

## DoR and DoD

**DoR:** Approved and independently reviewed REC/M1 specification, owner-approved versioned authority design, bounded IMP and fixed original source/scientific semantics. Evidentially NOT a future original data admission.

**Implementation DoD (NOT YET CLAIMED):** Exact PR HEAD passes Ruff/mypy/MkDocs, deterministic fictional positive and N01–N09 negatives, full CI and all relevant existing regressions, independently reviewed 04 exact-head implementation ACCEPT, repo DoD and delegated FIN. A new grant/host/source/readiness/IS release needs its own later owner approval. Do not infer protected readiness or economic release from draft CI or a GitHub merge.

**Hard boundary:** #308 OPEN/HOLD for historical execution; v1–v4 immutable, 365-day primary / 90-day deferred, T09b UNPROVEN_NOT_PASS, IS economics WITHHELD, OOS SEALED. No Gate E/PAPER/live.


## Standing LOCAL inspection boundary

Owner decision #357 / 7636000049 and SF-335 standing-local inspection V1 permit
reuse of accepted qualification and bounded private IS artifacts. This is not a
new Stage 6 execution/verifier grant or a G6 repeat. All producer/verifier
one-use permits, immutable original custody, resource controls and consumption
semantics in this historical contract remain unchanged. Ordinary artifact
viewing/restart performs no original reads or protected research invocation.
