# SF367 / PR404 interruption-safe implementation checkpoint

**WIP — not complete, not FIN eligible, not scientifically adopted.**
Stopped at the owner's allowance/checkpoint instruction. No further substantial
implementation or broad verification should be inferred from this checkpoint.

## Reference-first recovery

- Continue the existing [PR404](https://github.com/harishkamathuk/signalforge/pull/404)
  on `codex/sf367-population`; do not create another implementation branch/PR.
- Implementation checkpoint: **`5197479d736c5af5d67d9aac9b4a72a0a97df141`**.
  The following documentation-only commit adds this handoff; obtain final remote
  HEAD with `git rev-parse origin/codex/sf367-population` after fetching.
- Last independently accepted T1 checkpoint: `56a66f84444ee002e5e1b685fe3e7d1d8a87e48f`.
  Original baseline: `ff0577d2d70feaad9da3318b131cc831f3db50c7`.
- [00 conditional integration authority](https://github.com/harishkamathuk/signalforge/issues/367#issuecomment-7919480818).
- [04.65 accepted bounded T1 review](https://github.com/harishkamathuk/signalforge/pull/404#pullrequestreview-6444508972).
  This is not approval of the new integration delta. One substantive integrated
  **04.66** scientific review, COR as needed and subsequent applicable 00 decision
  remain required before FIN eligibility.
- [Proposed integrated contract](sf367-population-integration-v1.md) and
  [saved-evidence contract](sf367-population-saved-admission-v1.md).

## Implemented and preserved in Git

The checkpoint contains a fictional-only integrated path, with no authentic
population entry point or accepted integrated scientific verdict:

- `signalforge/explorer/population_cohort.py`: all four independent pinned
  custody/ACK/consumption/attestation checks before opaque parsing; complete IS
  oracle and categorical inventory reconciliation before eligible numerical
  checks; current control identity; minimal permitted IS field retention and
  disposal. Original `saved_evidence.authenticate_lane()` was extracted for reuse.
- `population_context.py`: population-only deterministic common window, opening
  buckets versus exclusive validity expiry, prospective-boundary exception,
  6–120 minutes and IS containment. `PopulationView` overrides coverage only.
- `population_source.py`: independently pinned ordered parent admission through
  the existing source reader/projector, no-gap/no-overlap joins, IS-only projection
  union, aggregate ancestry/projection digest. No excluded economic conversion.
- `population.py`: preparation, deterministic per-decision dispositions and final
  manifest-last registration in ArtifactStore; preserved occupied chart keys;
  per-decision PostgreSQL publication; immutable pending/resolved uncertainty
  journal in existing private logs; fresh reconciliation before resume.
- Existing persistence/API/Atlas paths discriminate explicit fictional population
  bindings/packets and PROPOSED assurance. Representative packets keep their
  existing schema/validator. Reader requires registered expected population data.
- PR403 correction: quoted leading-zero fixed-point forms accepted by the
  existing source parser retain exact lexemes; strict bare JSON-number grammar
  remains. Authentic original producer applicability is still unestablished.
- Added integrated PostgreSQL→actual API packet→real Atlas decoder/component tests,
  context edge tests and source-contract compatibility proof. Existing synthetic
  fixture helper gained optional parameters; its defaults are intended unchanged.

## Material design decisions and review risks

- Assurance is always `FICTIONAL_INTEGRATED_REVIEW_ONLY`, adoption `PROPOSED`,
  OOS economics/full-window R `NOT_VERIFIED`, OOS `SEALED`, execution_valid=false.
  Numeric R is transiently checked, discarded and withheld in registered charts.
  The proposed integrated scientific verdict is never emitted. T1 keeps its
  accepted separate verdict.
- Existing DB study classification must be FICTIONAL. All saved manifests require
  synthetic fixture identity. No new tables, service, route or authentic CLI.
- Integrated expiry-at-split handling follows the existing accepted
  `sf308_is_comparison._population()` exception. T1's conservative split behavior
  is unchanged. This distinction needs explicit independent scientific review.
- Parent-set pins are independently retained control inputs, not candidate
  sidecar assertions. Authentic pin provenance, original source applicability,
  actual LOCAL privilege/resource/performance assessment remain separate gates.
- Only existing historical-size-pinned parents enter the fictional orchestrator;
  do not silently extend representative-only observed-size/trusted LOCAL authority.
- Registration interruption between complete children resumes by comparison.
  An incomplete underlying ArtifactStore object/status write remains fail-closed
  and needs investigation; there is no automatic destructive repair.
- Previously COMMITTED journal history cannot authorize silently rebuilding a
  subsequently missing/corrupt chart. Source and saved originals are not reopened
  for committed lookup/reconciliation. No throughput/scale acceptance is claimed.
- Intended representative preservation is **not yet proven for this checkpoint**:
  the legacy regression batch below is red. Do not waive or downgrade it.

## Actual verification evidence — provisional worktree only

**No exact-final-HEAD green gate claim.** Tests ran on an evolving working tree;
some edits occurred while tests were running. Reuse old exact T1 evidence only
for unchanged behavior. Final integrated exact-revision verification is unfinished.

- Latest expanded new PostgreSQL integration run: **15 passed in 154.07s**.
  Command: `pytest -q tests/integration/persistence/test_sf367_population.py -x`.
  Includes actual Atlas decoder/component readback when installed node_modules
  are present, interruption/reconciliation, existing chart preservation,
  missing coverage, corruption/revocation, seams and independent OOS-parent pins.
- Earlier smaller integration runs: 6 passed; then 11 passed. These are not
  additional independent review or final-revision evidence.
- Population context tests: **3 passed**. Earlier boundary/lifecycle batch:
  **43 passed**. Atlas population+legacy chart contracts: **11 passed**; TypeScript
  `tsc --noEmit` subsequently passed after fixing env-index access syntax.
- Last scoped mypy: **11 source files passed**. Changed-file Ruff and whitespace
  checks passed during development. Full exact-head checks remain outstanding.
- **LATEST LEGACY REGRESSION BATCH IS RED:**
  `pytest -q tests/unit/explorer/test_population_context.py tests/test_sf367_boundary_source.py tests/unit/explorer/test_artifact.py tests/unit/explorer/test_lifecycle_wire.py`
  returned **3 failed, 57 passed, 15 errors in 18.18s**.
  Failures: `test_legacy_whitespace_retained_and_mapped_work_is_bounded`,
  `test_actual_creator_reuses_retained_qualification`,
  `test_oos_alternative_has_identical_inspection_content`.
  Many artifact setup errors report `Synthetic admission failed` through
  `generated_service()`. Root cause is **not diagnosed**; do not call these
  baseline failures or assume fixture-only behavior. Inspect chained exceptions.
- Full suites were not run. Prior T1's known local full-Ruff import-order issue and
  full-mypy script errors were documented on PR404; do not assume they explain the
  new regression batch. No current integrated CI result is claimed.

## Next independently implementable unit

**Restore and prove representative/artifact compatibility** before extending any
other behavior. Reproduce the three named failures in isolation with short/full
chained tracebacks; compare the exact T1 commit under the same environment.
Inspect the `authenticate_lane()` extraction, `decision_fields()` wrapper,
ArtifactStore receipt/model discrimination, source resource contexts/lexemes and
fixture defaults. Fix only demonstrated regressions, add a focused regression and
run the smallest impacted legacy subset. Do not weaken original validators or
scientific authority to make tests green. Record any environment-only cause with
actual baseline reproduction.

Then reconcile the proposed contract against code, complete targeted G1–G4,
qualification, missing/unsupported evidence and recovery review, run applicable
exact-HEAD gates once, update this same PR and produce the final reference-first
04.66 HOF. No claim that the full consolidated IMP is complete is justified yet.

## Reproduction and workspace safety

Repository `/home/harish/dev/signalforge`; use `.venv/bin/python`, pytest, Ruff,
mypy and MkDocs. Atlas dependencies already exist at
`apps/backtest-atlas/node_modules`; commands are `node_modules/.bin/tsc --noEmit`
and `node_modules/.bin/vitest run src/test/population-chart.test.tsx` from that app.

A disposable PostgreSQL 16 cluster was created at `/tmp/sf367-integrated-pg`,
loopback `127.0.0.1:55487`, user `signalforge`, database `signalforge_test`.
It is **stopped** at checkpoint; files are retained. It has marker
`signalforge:disposable-migration-tests:v1`, existing migrations through 0013,
and database client_encoding=UTF8 (cluster initialization selected SQL_ASCII).
Only this disposable database was used, never an existing LOCAL/private database.
If still present on the same host, explicit test restart is:

```sh
/usr/lib/postgresql/16/bin/pg_ctl -D /tmp/sf367-integrated-pg -l /tmp/sf367-integrated-pg.log -o '-h 127.0.0.1 -p 55487 -k /tmp' start
DATABASE_URL=postgresql+psycopg://signalforge@127.0.0.1:55487/signalforge_test SIGNALFORGE_DESTRUCTIVE_MIGRATION_TESTS=1 .venv/bin/pytest -q tests/integration/persistence/test_sf367_population.py -x
```

Verify disposable DB safety checks before any test rerun. If absent, follow the
repository's fresh disposable PostgreSQL procedure; never substitute a private DB.
Temporary source fixtures/API packets and old clean proof worktrees are under
`/tmp`; none is required source authority or committed protected evidence.

**Unrelated owner changes preserved and excluded:** modified `mkdocs.yml` and
untracked `docs/engineering/sf367-f02-population-context-rec-v1.md`. Do not stage,
reformat, discard or overwrite them. Read repository instructions and contracts;
this recovery note is navigation/evidence, not an additional permission grant.

No authentic population admission/publication, protected reads, historical run,
replay, requalification, G6 reuse, OOS economic decoding/disclosure, strategy
change, merge or release is authorized. SF367 OPEN; F01 OPEN; Stage 4.6 HOLD.
