# SF-258 — Opt-in hypothetical BTC path runner (Stage 5 implementation)

The `signalforge.research.scenario_execution` module implements **one**
explicitly selected research-only scenario, `BTC_OHLC_PATH_V1 /
0.1.0-proposal`. This is an assumption-conditioned counterfactual calculator,
**not a historical execution simulator**. The specification authority is
the merged [SF-254 architecture](../architecture/execution-scenario-modelling-contract-proposal.md),
[SF-255 research methodology](../validation/btc-momentum-baseline-v0-scenario-validation-v0-proposal.md),
and the parent #253 Gate B decision.

## Strict isolation

`ScenarioResearchRunner.run(ScenarioResearchRequest)` is a distinct Python
entry point. It has no broker adapter, no PAPER/live dispatch, no strict CLI
flag and no persistence into authoritative Fill, Position or Trade tables.
`HistoricalBarExecutionRunner`, `FAIL_CLOSED_V1`, `BOUNDED_FLAT_V1` and
NSE execution-valid paths are unchanged. There is **no implicit fallback**
between strict and hypothetical scenario lanes.

Each request must explicitly provide `ScenarioMode.SCENARIO_RESEARCH`,
`ScenarioAssumptionSet.btc_ohlc_path_v1()`, an audited
`RawDiagnosticSource` (or a *synthetic-only* test source), a frozen BTC
strategy selection, the frozen RAW profile, the completed-five-minute
indicator engine version, a provenance revision, UTC frozen research
boundaries, and a finite `ScenarioResourcePolicy`. Synthetic-only strategy
fixture variants also require an explicit identity-bearing
`synthetic_fixture_identity` beginning with `synthetic-`; protected
requests prohibit this test-only field. Synthetic scenario requests also
require independent **fixture metadata consistency**: a `fixture` provider,
`repository-fixture` acquisition adapter, `scenario-synthetic` source grid,
`SYNTHETIC_TEST_ONLY` limitation, no acquisition-evidence references and
matching fixture bar-provider identities. Changing only the diagnostic ID
cannot reclassify a Delta/provider evidence dataset as a synthetic fixture.
These defensive checks do **not** cryptographically authenticate the origin
of arbitrarily forged input data; a caller must not copy historical market
bars into a synthetic fixture. Protected source loading retains its separate
existing audit proof and fixed research-window/registry restrictions.
The request rejects unavailable source evidence, mismatched instruments,
strict-mode profile combinations and unregistered rule or budget variants.

The five registered, **explicitly versioned** subpolicy IDs are:

| Field | ID | Version |
|---|---|---|
| price path | `OPEN_HIGH_LOW_CLOSE` | `1.0.0-proposal` |
| ties | `REJECT_SAME_LEVEL_TIE_V1` | `1.0.0-proposal` |
| gaps | `OBSERVED_OPEN_FIRST_V1` | `1.0.0-proposal` |
| time boundary | `FIVE_MINUTE_EXPIRY_AFTER_FINAL_CLOSE_V1` | `1.0.0-proposal` |
| fill | `RAW_PROFILE_AFTER_BASE_V1` | `1.0.0-proposal` |

## Hypothetical event handling

On each observed one-minute OHLC bar, the **assumed** path visits Open,
High, Low and Close in that order, monotonically traversing intervening
levels. Intermediate crossing order is tagged `ASSUMED` in the trace;
the observed Open is tagged separately. No fractional timestamp, fictitious
tick, market trade, or actual exchange fill is created.

The scenario consumes the existing typed strategy `arm_intent()`,
`armed_policy()` and `post_fill_economics()` interfaces. Entry base is
the first reachable trigger, or the **observed Open** for a gap. RAW
entry-profile slippage applies **once** to that base. The strategy derives
the target from the resulting modeled entry. The first subsequent reachable
stop or target on the assumed path is the modeled close. The conditional R
and bucket-based holding span are not observed profitability or elapsed
sub-minute holding time.

The critical BTC completed-candle boundary is ordered:

1. Process the final constituent one-minute candle through Close.
2. Expire an unfilled prior ARMED setup at its five-minute validity end.
3. Evaluate the newly completed five-minute decision and arm if eligible
   and no OPEN state conflicts.
4. Process the *next* one-minute candle beginning at its observed Open.

The strict historical runner can evaluate a completed-five-minute decision
before expiring an unfilled ARMED setup at the next minute's Open. A synthetic
cross-run regression proves this known ordering difference: a strict blocked
decision can correspond to a fresh scenario ARMED opportunity at the exact
accepted validity boundary. This is **not** a claim that the strict runner
has been corrected; strict code and original SF-096 evidence **must not be
edited or reinterpreted** under this work item. The scenario carries OPEN state across UTC midnight and
preserves OPEN/ARMED at dataset end without inventing an exit.

A true order-changing same-level tie, in-minute cutoff without defined
precedence, malformed input, unsupported economics, or exhausted resource
budget fails closed. No other OHLC traversal is automatically substituted.
The accepted long-entry policy requires pre-entry invalidation strictly below
the trigger, and valid post-fill targets above entry, so order-changing
equal-level action ties cannot arise through valid frozen BTC policy. The
first-crossing helper still explicitly rejects a contrived same-level tie
with `SCENARIO_UNSUPPORTED` if a malformed private state bypasses policy
validation; a synthetic defensive negative test exercises this branch.
The maximum-outcomes budget is inclusive: exactly the permitted number of
outcomes is valid, and only an attempted excess fails the run. An already
full budget does not itself terminate otherwise valid later source candles.
The versioned `max_states` budget denotes **concurrent ARMED/OPEN lifecycle
slots**, not cumulative state transitions. The approved single-path runner
uses one typed active slot, so `max_states=1` is mandatory and a purported
higher-capacity policy is rejected at request construction. Event, trace and
minute-bar budgets independently bound cumulative processing.

When a completed-five-minute actionable decision is blocked by an existing
ARMED setup or OPEN position, the runner does not create another setup. It
records a separate `blocked_decisions` entry with the completed-candle UTC
interval, the blocking opportunity ID and its state, plus a
`blocked_actionable_count`. These records share the finite
`max_trace_records` evidence budget with path traces; they are never
presented as filled trades or eligible new opportunities.

## Identity, storage and interpretation

The input-only `ScenarioExecutionManifest` includes source and content
hash, audited diagnostic identity, derived five-minute close digest,
strategy/config, all five policy versions and their semantic hash, RAW
profile, continuous session, measured boundaries, versioned finite
budgets, calculation and repository revision. Its domain-separated
`scenario_run_id` excludes all *produced* state and result evidence.
The separate `scenario_result_id` is derived after processing.

On resource exhaustion or unsupported lifecycle failure, returned
`outcomes`, `trace` and `blocked_decisions` are empty to prevent
publishing partial or economically selective results. A separate failure
diagnostic retains `failure_bucket`, `last_complete_bucket`,
`failure_opportunity_id`, `failure_signal_interval_start` (when an
active setup remains), `terminal_active_state`, attempted
outcome/trace counts, and the blocked-decision count. These fields are
diagnostic provenance, not historical execution claims or point metrics.

`ScenarioResearchResult.write_new(path)` exclusively creates a new JSON
file, refusing an existing destination. Resolved parent directories under
`.signalforge-data`, `sf088` or `sf096` are prohibited, including paths
reached through directory symlinks. No default write occurs during
`run()`, and the protected source generation is never modified.

Each outcome carries `SCENARIO_CONDITIONED`; every result carries
`execution_valid=false`. Method validity is **not** performance validity.
Scenario-conditioned point statistics are allowed only after all 69,984
IS and 34,848 OOS frozen measured decision candles are observed, full
source and deterministic checks pass, and the measured unsupported count
is zero. Partial, synthetic or budget-limited calculations remain
`SCENARIO_METHOD_INCONCLUSIVE`, with no unconditional win rate, net
profit or PAPER/live decision.

## Synthetic regression

`tests/unit/research/test_scenario_execution.py` exercises the
registered identities, source gating, assumed entry/stop/target chronology,
single active position, BTC five-minute expiry/new-signal boundary,
profile sensitivity, budget exhaustion (including exact-capacity success),
failed active-state identity/last-complete-bucket preservation, bounded
blocked-signal reporting, deterministic run/result bytes, non-overwriting
output, protected-directory and synthetic-provenance negative guards,
cross-run strict/scenario expiry-order isolation, defensive same-level
tie rejection, and strict namespace isolation. It uses generated
one-minute bars and synthetic strategy decisions only; it never opens
SF-088 or SF-096 protected market archives.

Future Stage 6 historical experiments require a **separate** approval
after Stage 5 code review, CI and FIN. The market-data SF-098 and
possible-worlds #251 workstreams remain independent.


## T1 additional hypothetical path and diagnostic comparison (#298)

The preceding one-path description remains accurate for legacy
`BTC_OHLC_PATH_V1 / 0.1.0-proposal`. The bounded T1 change also registers
`BTC_OLHC_PATH_V1 / 0.1.0-proposal` with
`OPEN_LOW_HIGH_CLOSE / 1.0.0-proposal` and a distinct
`btc-olhc-path-scenario-v1` calculation identity in both new OLHC manifest
fields. Legacy OHLC manifests retain `btc-ohlc-path-scenario-v1`.
The other four explicit versioned policies and the frozen typed strategy
lifecycle are unchanged. Under #298, only synthetic diagnostic requests could select OLHC. Under
#308, the separate versioned `SF308_HISTORICAL_V1` historical admission
contract also permits OLHC **only** with the frozen SF-095 original-source
audit lineage; protected execution remains hard-disabled pending a distinct
owner decision. Legacy OHLC, strict, NSE and the pre-existing protected
90-day/year launchers remain unaffected.

`signalforge.research.t1_synthetic_comparison.compare_synthetic_paths`
accepts an independently replay-verified OHLC result and independently
replay-verified OLHC result from *identical fictional fixture, BTC strategy,
session/windows and RAW profile*. Its bounded fail-closed in-memory projection
contains only hypothetical lifecycle/source-signal counts, denominators,
cautious signal-interval correspondence, policy identity and synthetic status;
it does not write files or publish R/P&L. A missing, partial, mismatched,
unsupported or unbounded result raises a withholding error instead of
returning a partial comparison.

Two typed test oracles S01 and S02 prove opposite entry/invalidation and
TARGET/STOP outcomes, respectively; see
`docs/validation/btc-momentum-baseline-v0-scenario-validation-v0-proposal.md`.
Additional S03–S16, AC01–AC16, regressions, independent review and
exact-head CI remain prerequisites to completion under owner
[IMP approval](https://github.com/harishkamathuk/signalforge/issues/298#issuecomment-7259605990).
The comparator does not upgrade synthetic method status, prove historical
chronology, release OOS economics or authorise PAPER/live.


## SF-308 — guarded historical diagnostic engineering (owner #7261397047)

The operator path in `scripts/sf308_guarded_diagnostic.py` is a **separate,
fail-closed integration** for exactly OHLC/OLHC × REFERENCE_RAW/ADVERSE_RAW,
not a modification to the frozen SF-260 protected OHLC launcher, synthetic
SF-296 operator, NSE/strict execution, raw fill semantics or BTC strategy.

For protected original source admission, `sf308_historical_identity.py`
requires the exact SF-095 `generation-0001` identity and immutable original
SF-088 independently recomputed audit SHA, rather than trusting canonical
zero duplicate/rejected counters alone. The original source is still
`UNQUALIFIED_HISTORICAL_METADATA` and `execution_valid=false`; no contract
tick-size applicability, real fills or economic conclusion is promoted.
The new historical request is explicitly opt-in
(`historical_admission=SF308_HISTORICAL_V1`), and legacy OHLC requests/manifests
remain unchanged. A dedicated detached v2 verifier conditionally accepts
only this original audit/manifest identity when independently supplied by
the guarded parent; generic saved files cannot grant themselves authority.

The operator reuses the existing Linux user-systemd scope, cgroup limits,
RLIMIT/timeout, 0700/0600 custody, exclusive no-replace commit and independent
worker receipt / parent acknowledgement pattern. The worker replays separately,
writes canonical v2 plus independent source-quality and ADR-011 strict
companions, and the parent re-reads the same original bytes and verifies T2.
The `sf308_is_comparison.py` collector requires all four parent-committed,
cross-identity-compatible sets before a sanitized non-economic IS-only
population is even computed. It censors at the frozen IS boundary and never
exposes raw outcome paths, IS or OOS modeled R, stop/target composition,
OOS signals, exact event timestamps, profile ranking or strategy performance.

**Current operating permit = DENIED.** The protected CLI is deliberately hard
disabled via `PROTECTED_EXECUTION_DECISION=None`; no ad hoc grant JSON, path,
profile or test fixture can override it. The value must not be filled without
a separate approved protected-study owner gate and review. Even after a future
permit, the operator emits IS-only non-economic population counts ONLY after
all four independently verified committed sets pass; otherwise it publishes
a fixed generic denial. Any real IS-count release requires a distinct
pre-exposure owner/04 study grant and independent saved-science qualification.
This engineering increment does not authorise SF-088/SF-095 protected reads,
Gate D/E, T09b PASS, historical execution or economic release.

Fictional guarded-host acceptance calls the exact `_parent`/`_worker`,
source/strict/v2 and receipt/ack verification path with mocked external
systemd supervision in CI. It is NOT evidence of real-host cgroup enforcement
or authentic historical source/IS science. Full original source custody,
T09b applicability and the prospective study preregistration are independently
gated before the first actual non-economic protected feasibility run, and a
future conditional gross-R economic study must also satisfy existing
#293 ER-01–10/G1–G7 and explicit 00 Gate D.


## SF-308 — authorised bounded gross-R reporting implementation (NOT an economic release)

Binding owner implementation authority: [#308 #7263386837](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7263386837); frozen objective/thresholds #7263271771, scenario-conditioned cohort decision #7263342593, independent 04 scientific ACCEPT #7263361420. This does NOT authorise a protected source run, economic release, Gate D/E or paper/live.

`signalforge/research/sf308_is_economic_report.py` privately validates all four original scenario-result-v2/source-quality/ADR-011 strict/worker-receipt/parent-ack bytes using the existing SF-308 T2 detached verifier. It reconstructs **IS-only** hypothetical modeled gross R and population counts without candle/strategy replay; the original immutable private v2 and sealed OOS bytes remain intact. A=all IS-origin created opportunities; B=separate blocked actionable signals; Q=scientifically qualified IS-contained CLOSED, X=A−Q. An IS-origin signal ending exactly at the split is counted, while 1m entry/exit buckets starting at the split are OOS, hence not Q. Later OOS close/STOP/TARGET does not change the IS right-censored status. Exact Decimal thresholds: each Q≥100, exclusion X/A≤0.25; all four mean R≥+0.10 → POSITIVE, all four ≤−0.10 → NEGATIVE, otherwise INCONCLUSIVE. No pooling, tuning, winner selection or inference that assumed paths are actual fills. Failed mandatory science/custody admits no economic output; INVALID before WITHHELD before quantitative classification applies at the governed protected release boundary.

`scripts/sf308_is_economic_report.py` is **synthetic-only** for actual guarded-fictional proof: requires the existing private 0700 operator root, original four T2 sets and a 0600 owner-UID-bound local grant with exact five evidence SHA hashes per set, same revision, owner recipient and non-revoked synthetic study. Generic refusal on invalid grants, corrupt bytes or omitted `--synthetic-only`. This is an **engineering demonstration only**; local UID/fixture grant and simulated systemd in CI are not authenticated real historical economics, actual external cgroup proof or protected Gate D.

**Important remaining protected-study gap:** a reviewed, versioned separately authenticated future real-source owner release facade linked to an explicitly approved economic study, 04 independent exact-head review, study-specific #293 ER-01–09 / G1–G7 and postrun ER-10 authentic science, 03 original source attestation, actual WSL/linux P2 resource/custody control proof, separate 00 economic Gate D and explicit protected permit. Protected script `sf308_guarded_diagnostic.py` continues to hard-disable original source access (`PROTECTED_EXECUTION_DECISION=None`). This merge candidate must never be treated as a release authorisation. Existing #305/PR #306 remain parked.
