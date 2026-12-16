# SF-335 bounded extraction: field and validation map

Status: fictional-only integration harness. Historical access remains reserved
by issue #335. No saved-result existence, hash match or verifier disposition
constitutes owner disclosure authority.

## Narrowest useful route

The structural verifier `prospective_saved_verifier.verify_scenario_v2_saved_structure`
returns COMPLETE/WITHHELD; it does not return a four-record browser slice.
`scripts/sf308_protected_v2_custody.read_committed_set` returns four document
blobs plus producer receipt and ACK **per lane**. Those documents are the
canonical scenario result, actionable oracle, source-quality companion and
strict-reference companion. Authentication may read whole mixed-window
containers, so it requires explicit owner authority before opening them.

After owner approval, the trusted local boundary must authenticate existing
custody and source-replay attestations, validate the original saved structure,
compare all four source/configuration bindings and full actionable oracles,
run `cross_lane_decision_causes`, then select the exact approved interval end.
Retain any earlier causal blocker internally; release only its verified state.
Do not use `verify_protected_science_sources`: that performs a new source
oracle calculation and runner replay. No replay is needed for this bridge.

The fictional harness exercises byte-bound records and the existing Atlas
projection without pretending that its minimal schema-shaped companions
satisfy historical scientific admission. It accepts pre-supplied bytes only.
It cannot open originals and cannot unlock historical mode.

## Saved field map

All outcome paths below are under `scenario-result-v2.result.outcomes[]`.
Existing decoding uses `scenario_reportability._decode_canonical`, `_utc`,
`_number`; the model is `ScenarioOutcome.prospective_mapping`.

| Atlas concept | Saved path / role | Availability and condition | Validation / projection |
| --- | --- | --- | --- |
| Decision | `sf308-actionable-decisions-v1.actionable_5m_decision_ends[]`; outcome `signal_interval_start`, `signal_interval_end`; blocked `interval_start`, `interval_end` | Exact saved completed five-minute interval | Match authenticated oracle, source/configuration and all four lanes; no heuristic join |
| Scenario | `manifest.assumptions`, `manifest.fills`, `manifest.mode_and_schema` | Required | Exact two registered paths × two RAW profiles |
| Membership / opportunity | `opportunity_id` or `result.blocked_decisions[]` | CREATED/BLOCKED exclusive per decision | IDs stay internal; exactly one membership per lane |
| Blocker | `result.blocked_decisions[].blocking_opportunity_id`, `blocking_state` | BLOCKED only | Existing causal checker verifies earlier saved opportunity and ARMED/OPEN at decision; output state only |
| Lifecycle | `state`, `reason`, `terminal_event_bucket` | Saved; projector supports CLOSED STOP/TARGET, EXPIRED invalidation/validity, BLOCKED | ARMED/OPEN cutoff censoring, REJECTED and other reasons withheld |
| Entry | `entry_price`, `entry_bucket` | Nullable; required for supported CLOSED | Positive saved price and bucket; never zero-fill null |
| Modeled stop / target | `modeled_stop_price`, `modeled_target_price` | Model nullable; current fictional CLOSED path requires both | Keep distinct from unsaved independent signal stop; no inferred target |
| Exit / R | `exit_price`, `exit_bucket`, `r` | CLOSED only in current projector | Saved scenario-conditioned gross R; no recalculation or execution-valid claim |
| Raw trigger / signal stop | No dedicated fields in outcome/oracle | UNAVAILABLE from these inputs | Do not equate with modeled entry or stop |
| Events / base | `result.trace[].bucket_start`, `action`, `ordering`, `from_level`, `to_level`, `modeled_base` | Saved trace may exist; no opportunity ID | Nonempty traces withheld by current projector; no inferred attribution or intraminute timestamps |
| Validity / cutoff | `valid_until_boundary`, `strategy_cutoff_boundary`, `attempted_entry_bucket` | Nullable / lifecycle conditional | Current projection omits these; unsupported terminal economics withheld |
| Candles / indicators | Separate source, not outcome/oracle | Fictional candles separately checked; persisted indicator values UNAVAILABLE | Never reconstruct from outcomes or rerun strategy |

Reference CLOSED economics are saved decimal strings in fictional v2; adverse
CLOSED economics must validate internally but are WITHHELD in that browser
contract. This is a fictional display policy, not authority to disclose genuine
Reference values. Authentic display policy remains a separate owner decision.

## Validation responsibilities

| Responsibility | Existing code | Reuse status / gap |
| --- | --- | --- |
| Original lineage | `sf308_historical_identity.require_original_lineage` | PARTIAL: original source read cannot be used without approval |
| Saved run/result identity | `ScenarioExecutionManifest.run_id`, `scenario_reportability._identity`, `prospective_saved_verifier.verify_scenario_v2_saved_structure` | REUSABLE after authentic custody; verifier returns disposition only |
| Receipt / producer ACK | `scripts/sf308_protected_v2_custody.read_committed_set` | REUSABLE for owner-local physical custody; not invoked by in-memory harness |
| Fixture byte binding | Custody `worker_receipt`, `parent_ack`, `evidence_file_ids` | REUSABLE for synthetic consistency, not independent T2 authentication |
| Existing replay attestation | Custody `verifier_attestation`, `require_attestation`; private-disclosure `_read_four` | PARTIAL: reuse comparisons, never create a new genuine attestation or invoke aggregate release |
| Verifier ACK / consumed scopes | `scripts/sf308_is_private_disclosure._read_four` | PARTIAL: harness checks pinned ACK shape; physical custody and consumed grants absent |
| Common decision / lanes | `sf308_science_v2.verify_actionable_partition`, `cross_lane_decision_causes` | REUSABLE; fixture projector checks oracle identity and all lane memberships |
| Bounded projection | `project_fixture.project_fictional_decision`; `extract_fixture.extract_fictional_window` | Fictional implementation only; authentic authority and trusted admission MISSING |
| Frontend admission | `src/signalforge/presentation.ts` | REUSABLE fictional v2 runtime validation across all three cases; separate candle conversion not wired |

## Candle and boundary semantics

Canonical market data uses half-open UTC minute intervals. A completed
five-minute signal becomes actionable at interval end. Scientific IS decision
membership is `is_start < signal_end <= split`; entry/exit bucket starts must
be `< split` for contained economics. The fictional projector uses a stricter
`< split` decision policy and rejects cutoff-censored states. Do not silently
broaden that policy when adding authentic integration.

`historical_dataset_store.LocalHistoricalDatasetStore` supports canonical
historical bars, including `historical-bars-schema-v1` Parquet. Saved bar paths
include `bucket_start`, OHLC decimal strings, integer `volume`, quality and
provider provenance; manifest/grid supplies interval and price basis. ADR-010
requires valid OHLC, uniqueness, explicit missingness and no fabricated bars.
Actual price units/basis and whether volume represents contracts or something
else must be authenticated from the selected source; integer volume alone does
not prove a unit. No authentic source or context window is approved here.

The harness admits only a separately supplied fictional canonical candle
document. Its source binding matches the oracle; that does not prove historical
price provenance. Rows are checked rather than reconstructed. IndicatorEngine
computes snapshots during evaluation, but inspected outcome/oracle schemas do
not save those indicator values. Display unavailable or omit indicators.

## Remaining gates

- P1, 00 with 02/04: approve one exact decision, four lanes, custody records,
  permitted fields, candle source/window and mixed-container authentication.
- P1, 02/04: trusted original admission and bounded allowlist; no browser-side
  filtering of original containers and no OOS metadata/proxies.
- P1, 02: separately versioned authentic frontend and candle admission. Keep
  arbitrary text, source IDs, paths, receipts and hashes out of browser output.
- P2, 04: disposition of missing setup/indicator snapshots, trace attribution,
  cutoff semantics and unsupported terminal states; never impute values.
- P2, operator/04: local UI verification and authentic four-lane reconciliation
  are distinct tests. Neither is established by the in-memory fixture suite.

No database, scientific simulation, original-source reader, upload, public
listener or historical admission switch is introduced. This fictional-only
follow-up builds on merged PR #351 and reuses its accepted lifecycle/economic
checks. It does not repeat or extend authentic admission. Independent review,
CI and applicable DoD apply to this follow-up before its own eligible FIN.

The original four WSL changes were preserved in a separate Git commit before
reconciling merged develop. The harness is retained because it adds the distinct
packet/candle-window boundary and combined allowlist absent from the original
projection. Tests cover all three cases, caller immutability, record pins and
resealed cross-lane disagreement, fixed-error denial, 120-row and byte budgets,
and candle split-boundary behavior. Frontend code and launch modes are unchanged.
