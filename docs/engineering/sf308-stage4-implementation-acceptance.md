# SF-308 Stage 4 — fictional implementation acceptance trace

**Scope:** PR #327 only, prospective `sf308-scenario-conditioned-science-v2`.
**Authority:** 04 design ACCEPT [#7462146529](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7462146529) and owner-delegated Stage 4 IMP.
**Science:** [accepted v2 contract](../research/sf308-scenario-conditioned-scientific-contract-v2.md) at the reviewed `develop` baseline. This document records **test targets**, not completed scientific or execution authorisation.

All evidence is fictional only. The protected economic-release adapter remains hard-disabled; v1 protected evidence and strict observational admission remain untouched. `run_verified` on fictional fixtures does not claim authentic historical full-study validity.

| Accepted criterion | In-scope evidence / baseline regression | Remaining exact-head acceptance condition |
| --- | --- | --- |
| AC01 — four explicit path/RAW identities, non-execution-valid, canonical manifests | `test_scenario_execution.py::test_replay_identity_and_budget_sensitive_run_id`; `test_sf308_science_v2_custody.py::test_four_independent_fictional_lanes_require_complete_custody` | All four identity/receipt combinations verified at final HEAD; wrong path/profile denied |
| AC02 — entry/invalidation paths and strict separation | `test_scenario_execution.py::test_t1_s01_approved_exact_trigger_entry_then_stop_vs_preentry_invalidation`; v2 detached event replay | Separate strict UNKNOWN does not convert to observational PASS |
| AC03 — stop/target modeled order | `test_scenario_execution.py::test_t1_s02_prior_open_target_first_vs_stop_first`; v2 detached replay | Path-specific forged crossing rejected |
| AC04 — same-bucket, expiry, cutoff, unsupported-order denial | `test_scenario_execution.py::test_armed_time_cutoff_at_minute_boundary_is_determinate`, `test_t1_explicit_allowlist_rejects_mixed_and_unknown_olhc_rules` | No unsupported case treated as routine X exclusion |
| AC05 — completed-5m no-lookahead | Existing scenario completed-candle replay and `sf308_science_v2.actionable_decision_oracle` | Future-only input perturbation cannot change earlier source-derived decision IDs |
| AC06 — independent actionable completeness and lifecycle cohorts | `test_sf308_science_v2.py::test_omitted_saved_action_rejected_by_oracle_before_runner_replay`, `test_altered_actionable_oracle_fails_closed`; `sf308_is_comparison._population` | A/B cohort identity changes across paths must be causally explained by registered active state |
| AC07 — split, IS censoring and OOS evidence restrictions | `test_sf308_is_economic_report.py::test_cutoff_same_is_different_oos_and_cross_window`, `test_g5_pair_of_admissible_four_set_saved_runs_oos_independence` | V2 admission never releases sealed OOS, invalid OOS causes only coarse denial |
| AC08 — fail closed source, evidence, replay, T2 | `test_sf308_science_v2.py`, `test_sf308_science_v2_custody.py`, `test_sf308_guarded_diagnostic.py::test_sf308_protected_mode_denied_before_loader_or_operator` | Missing/forged oracle, source, strict, receipt, parent ACK, or replay proof denied |
| AC09 — ADR-011 strict observer unaffected | `test_scenario_execution.py::test_strict_runner_namespace_and_default_unchanged`, `test_sf260_b3_rehashed_early_stop_suffix_cannot_become_known_ineligible` | V2 fictional UNKNOWN accepted only for conditional science, never strict observed PASS |
| AC10 — non-pooled four-lane science | `sf308_science_v2_fictional._verify_four`, `test_four_independent_fictional_lanes_require_complete_custody` | Missing/swapped/different study lane denied, no best-lane selection |
| AC11 — exact Q/X and gross modeled-R sign thresholds | `test_sf308_is_economic_report.py::test_independent_exact_threshold_classification`, `test_independent_cohort_and_exclusion_boundary`; existing `classify_four` reused | No directional disclosure absent separate owner release |
| AC12 — 90-day and legacy protected grant cannot release | `test_sf308_is_economic_report.py::test_protected_release_grant_rejects_mismatched_authority`, `test_sf308_guarded_diagnostic.py::test_sf308_v4_protected_other_three_scenarios_denied_before_operator` | V2 fictional entrypoint has no protected/grant mode |
| AC13 — fictional-only protected-data boundary | `scenario_execution.ScenarioResearchRequest` frozen synthetic validation; `sf308_science_v2._fictional`; `test_scenario_execution.py::test_scenario_output_refuses_protected_data_root_and_symlink` | No protected source bytes loaded under fictional v2 operator |
| AC14 — revision, custody and independent review | Worker receipt/parent ACK hashes/nonce/revision/scope and exact-head GitHub Actions | FIN only after green CI, independent 04 exact-head ACCEPT and DoD; this matrix is not that acceptance |

## M1 and M2 negative acceptance

- **M1 decision omission:** forge internally consistent saved scenario population and ordinary identities with omitted actionable close. Independently recomputed source oracle must deny even if saved counts/old hashes agree.
- **M1 event forgery:** keep valid source decision set, inject source-inconsistent assumed entry/stop/target/crossing into saved event trace and outcome, rehash; detached source-based registered model replay must deny.
- **M2 custody:** missing strict-reference, absent oracle, missing parent ACK or receipt, substituted or rewritten receipt bytes, mixed v1/v2 receipt, changed strict status and forged worker-side hashes must deny. Only source-audited present strict UNKNOWN may be scenario-compatible when all independent conditional science checks pass; observational PASS remains forbidden.

The former test names are live repository evidence targets; some were created for earlier contracts, and their passing alone **does not** prove the stronger Stage 4 v2 interface. Missing direct M1/M2 assertions must be added rather than inferred from similar legacy tests.

## DoD and residual gates

No final qualification may be claimed without deterministic fictional outputs, complete source decision and event verification, strict state provenance, independently trusted parent receipt/ACK, full four-lane cohort/IS checks, and executable fail-closed negative fixtures. CI: `git diff --check`, `ruff check .`, `mypy signalforge`, `mkdocs build --strict`, `pytest -s` (sharded CI accepted with retained aggregation), and relevant golden comparisons. Independent 04 exact-HEAD implementation review must follow. Stage 5 integrated fictional scientific readiness and Stage 6 protected execution are separate gates; neither is granted here.
