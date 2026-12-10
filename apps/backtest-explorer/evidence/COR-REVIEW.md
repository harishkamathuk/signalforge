# SF-335 — A01–A05 narrow correction evidence

Scope: fictional-only correction of the independent MODIFY disposition on
PR #351, reviewed parent `dd33b0f366c81b2f69d048c32e9ae8931e6a028d`.
No historical reader/admission, strategy changes, replay or original data.
The separate uncommitted WSL extraction work is excluded from this correction.

| Finding | Correction | Falsifiable evidence |
| --- | --- | --- |
| A01 P1 | Validate every causal outcome, canonical field presence, five-minute validity, entry/invalidation/expiry bounds and holding span; fix F1 expiry, S01 illustrative placement and earlier target/economics | `test_rehashed_lifecycle_and_economics_forgery_is_denied`: late expiry, missing target/validity/span, forged earlier blocker, boundary entry/invalidation; all 12 lanes in `test_all_lanes` |
| A02 P1 | Approved baseline config; target, profile-adjusted crossing exit and exact saved R validation under independent 28-digit Decimal context, including hidden adverse rows | Forged R=99/target/exit and hidden adverse variants in the same denial matrix; `test_decimal_validation_is_independent_of_ambient_context`; frontend R/target rejection test |
| A03 P2 | Explicit chart-adjacent source disclaimer; comparison explanation derived from admitted records rather than case assertions | Backend wrong-lane denial; frontend re-keyed lanes update explanations, stale injected explanation is denied; production browser walkthrough |
| A04 P2 | Separate bounded denial, existing IS primitive invariance and existing four-lane research noninterference from future Atlas projector qualification | `test_distinct_fictional_post_split_outcomes_do_not_change_is_primitive`; existing `test_same_is_different_oos_no_economic_information_flow` in `tests/unit/research/test_sf308_is_disclosure_integration.py` |
| A05 P3 | Invented volume units and bucket placement, ARMED/OPEN blockers, loopback-only operational limits and no authentic mode documented | README, chart and TechnicalDetails; browser desktop/mobile checks |

The browser presentation carries no source IDs, receipts, hashes or arbitrary
saved text. Runtime admission does not authenticate a re-keyed projection's
scientific origin: original envelope/lane binding belongs to Python admission.
The frontend test challenges explanation fidelity after re-keying; it does not
claim that unsigned browser JSON authenticates lane identity.

Clean-checkout delivery also required restoring the omitted app `src/lib`
helpers. The broad root Python ignore rule previously hid required imports.
Generic server error handling emits a fixed code/page. A dedicated workflow
now explicitly executes app-specific tests, types, lint and build.

Local commands from the repository root:

```sh
python -m pytest -q apps/backtest-explorer/evidence
python -m pytest -q tests/unit/research/test_sf308_is_disclosure_integration.py::test_same_is_different_oos_no_economic_information_flow
ruff check apps/backtest-explorer/evidence
git diff --check
```

From the app directory after locked dependency installation:

```sh
npm test
npx tsc --noEmit
npm run lint
npm run build
HOST=127.0.0.1 PORT=4177 node .output/server/index.mjs
```

Exact corrected revision, executed check results, browser observations and
review limitations are recorded in the separate timestamped WSL correction
report after validation. This file maps findings to tests; it is not an
independent ACCEPT decision. Keep #351 draft/unmerged and #335 open.
