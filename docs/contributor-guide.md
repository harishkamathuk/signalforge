# Contributor Guide

Use this guide to set up a development checkout, inspect a reference strategy,
run focused checks and prepare a bounded contribution. For a regular user
installation and first simulated backtest, use [Getting Started](getting-started.md).
The project is a developer preview, not a stable release or approval to trade.
See the [capability reference](capabilities.md) and
[contribution entry point](https://github.com/harishkamathuk/signalforge/blob/develop/CONTRIBUTING.md).
Public repository access does not establish an explicit open-source licence.

## Development setup

Use Linux/Bash, Git, Python 3.12 with venv and pip, and access to GitHub and a
Python package index. The package declares Python 3.12 or later; CI validates
Python 3.12. Do not assume every newer interpreter or operating system has
been tested. Earlier workstation qualification in
[#232](https://github.com/harishkamathuk/signalforge/issues/232) used WSL2
Ubuntu 24.04.4 and Python 3.12.3; its full workstation runbook remains a
separate work item. Earlier independent public installation and research
journeys used Debian 13 and Python 3.12.14. These are historical environment
observations, not fresh qualification of this guide.

From a directory where a new checkout is appropriate:

```bash
git clone https://github.com/harishkamathuk/signalforge.git
cd signalforge
git switch develop
git rev-parse HEAD
git status --short
python3.12 --version
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev,docs,research]'
signalforge --help
```

For review of a candidate, use the agreed exact candidate commit instead of
the moving develop branch. Record the revision and installed versions
(`python -m pip list`). A regular user installation uses `pip install .`;
the editable development installation reflects source edits and includes
Ruff, mypy, pytest and coverage (dev), MkDocs and generated API support
(docs), and PyArrow (research). This focused journey needs no running
PostgreSQL server, broker, credentials or protected data. The base package
does include PostgreSQL client dependencies.

## Find your way around the code

- `signalforge/config/`: typed configuration, identity and strategy registration.
- `signalforge/domain/`: canonical domain facts, values and invariants.
- `signalforge/runtime/`: completed-candle processing, indicators, strategy
  policy, lifecycle and execution coordination.
- `signalforge/adapters/`: external-system boundaries.
- `signalforge/persistence/` and `alembic/`: storage contracts, mappings and migrations.
- `signalforge/research/`: research orchestration and modelling.
- `tests/unit/`, `tests/integration/`, `examples/`: tests and public examples.
- `docs/`: normative strategy references, ADRs, engineering and user guides.

Use the [engineering Definition of Done](engineering-definition-of-done.md)
and [Python documentation standard](python-documentation-standard.md).
Generated API pages supplement source and tests; neither replaces accepted
versioned strategy rules or architecture decisions.

## Read a reference strategy

Start with the [RSI reference strategy](strategies/rsi-mean-reversion-v1.md)
(`rsi_mean_reversion_v1 / 1.0.0`). It is an experimental architecture fixture,
not an accepted production strategy or a live PAPER approval.

From the repository root, inspect the following existing files:

- `signalforge/config/rsi_mean_reversion_v1.py`: frozen typed configuration.
- `signalforge/runtime/rsi_mean_reversion_v1.py`: concrete policy.
- `signalforge/runtime/strategy.py`: shared typed contract.
- `signalforge/config/strategy_registry.py`: explicit versioned registration.
- `tests/unit/config/test_rsi_mean_reversion_v1.py` and
  `tests/unit/config/test_strategy_registry.py`: configuration and selection.
- `tests/unit/runtime/test_rsi_mean_reversion_policy.py` and
  `tests/unit/runtime/test_rsi_mean_reversion_replay.py`: policy and replay.

Compare the strategy's RSI-only requirement with the shared runtime contract.
Read tests for the exact threshold boundary, frozen configuration rejection,
expiry, non-positive risk and shared session safety. These tests show how
a strategy can express different policy without introducing strategy-ID
dispatch into the shared lifecycle.

[ADR-008](architecture/decisions/ADR-008-strategy-runtime-boundary.md) governs
the stable engine plus strategy-code architecture. Strategies own versioned
configuration, indicator requirements, qualification, raw entry and stop intent,
validity, pre-entry invalidation and post-fill economics. Shared code owns
completed-candle ordering, canonical indicators, tick normalization, execution
facts, lifecycle transitions, persistence, idempotency, recovery and compulsory
session safety. Strategies consume read-only facts and produce typed decisions
and intents; they cannot manufacture authoritative fills or mutate durable
state directly. Registration does not guarantee availability in every mode.

For an approved new strategy, agree explicit rules and version first, implement
the typed policy and registration, write positive/negative tests, verify runtime
compatibility and request applicable scientific and technical review. Do not
copy Strategy V1's particular rules into shared code. When a change materially
alters a reusable strategy-facing abstraction, apply ADR-008's cross-strategy
proof discipline (normally three materially different strategy shapes where
practicable); this is conditional, not required for every strategy-local edit.
No new strategy is needed for this walkthrough.

## Run focused development checks

Stay in the repository root with the development environment active. These
selected reference tests use public fixtures/in-memory execution; do not
inherit operational database or broker environment variables. Use a clean
shell, not an operational session.

```bash
python -m pytest -q tests/unit/config/test_strategy_registry.py \
  tests/unit/config/test_rsi_mean_reversion_v1.py \
  tests/unit/runtime/test_rsi_mean_reversion_policy.py \
  tests/unit/runtime/test_rsi_mean_reversion_replay.py \
  tests/integration/research/test_research_cli_golden.py
ruff check .
mypy signalforge
mkdocs build --strict
git diff --check
```

Stop and investigate any failed command or unexpected skip before reporting
success. These focused tests are not the complete suite. GitHub CI runs static
checks, four pytest shards with coverage, disposable PostgreSQL integration
tests and aggregate validation. The PR's exact candidate revision must pass
applicable gates. The local whitespace command checks unstaged changes; also
check staged changes and the committed PR diff as appropriate.

## Pytest shard allocation

Test modules are assigned to the four pytest shards by the checked-in
allocation manifest `scripts/ci_pytest_shard_allocation.json`, validated
fail-closed at every use: the stored allocation must be exactly what the
recorded longest-first rule (cost descending, module path ascending;
least-loaded shard, ties by label `A<B<C<D`) reproduces from the stored
per-module costs. Whole-module boundaries and collection order are
preserved; any mismatch between collected test modules and the manifest
(missing or obsolete modules) fails collection closed.

Generation is explicit and never part of ordinary CI execution. After
adding, deleting or renaming a test module — or when refreshing timings
from natural successful CI runs — regenerate the manifest from an observed
timing-costs document and review the diff like any other source change:

```bash
python -m scripts.ci_pytest_shards generate <costs.json> \
  scripts/ci_pytest_shard_allocation.json
```

The costs document records provenance (source runs, method) and one
planning cost per module in JUnit seconds, or `null` for a module without
observed timing (such as a newly added test module before CI timing data
exist). Removing a test module requires deleting its entry from the costs
document and regenerating the manifest. Missing timings are planned
conservatively at the largest observed cost, are listed explicitly under
`missing_timing`, and — like all recorded costs — are planning estimates,
never guaranteed duration bounds. Estimated weights do not bound actual run
duration.

Rollback is a single revert of the manifest and helper: every integrity
gate (inventory completeness and disjointness, exact executed test
identities, coverage verification, migration safeguards, aggregate
fail-closed validation) is independent of the allocation table.

SF-430's modelled expectation is a critical-path shard of about 410s
pytest time. The longest shard is granularity-limited by the indivisible
whole module `tests/integration/persistence/test_sf367_population.py`
(~410s observed), so whenever total suite duration puts ~410s above 125%
of the mean shard duration (as on the 168-module Task 1 baseline, ~127%
of mean; ~122.5% on the reconciled 172-module inventory), exceeding 125%
is a recorded granularity-limited exception, not a compliance failure.
Operational acceptance targets (median critical-path job wall <=500s,
median maximum-shard JUnit time <=440s, median aggregate runner wall
increase <=10%, across five natural successful develop CI runs) are
proposed targets, not measured results.

## Reproduce the smoke example

```bash
result_dir="$(mktemp -d)"
signalforge research run --experiment examples/research/golden-experiment.json \
  > "$result_dir/golden-result.json"
python -m json.tool "$result_dir/golden-result.json"
sha256sum "$result_dir/golden-result.json"
```

Check exit status before interpreting output. The existing golden fixture
produces two realized simulated wins, gross P&L 4, mean realized R about 0.667
and undefined profit factor (null). The earlier independently verified output
digest was `e6e23005fefd61bede656252471c9700e8f157dc211693d1d1a5bff2f0acd9a5`.
Compare against the current committed golden tests and fixture; investigate
a discrepancy instead of updating expected values to fit it. Record the
actual digest, revision and environment. See the
[Trader and Research Guide](trader-research-guide.md) for interpretation.
These duplicate synthetic inputs demonstrate software behavior, not
independent market evidence, profitability or suitability for real capital.

## Keep database testing separate

The focused journey above does not require a database server. For ordinary
persistence development, use a dedicated development database and the
[persistence development guide](persistence-development.md). Supply
`DATABASE_URL` explicitly; the application does not automatically load
.env files. Verify database identity before migration commands. Do not use
an operational database or export real credentials in reports.

**Destructive migration tests are different.** The migration test module
intentionally downgrades to base and deletes tables/data. Its fixture
requires the explicit opt-in `SIGNALFORGE_DESTRUCTIVE_MIGRATION_TESTS=1`,
a URL naming `signalforge_test` on localhost or 127.0.0.1, the connected
database name `signalforge_test`, role `signalforge`, and the database-owned
marker `signalforge:disposable-migration-tests:v1`. Without DATABASE_URL
the fixture skips; with unsafe settings or a missing marker it fails.
These guards are necessary, not proof that an arbitrary database is disposable.

Use the repository's existing CI workflow for full database-backed validation.
CI provisions a fresh PostgreSQL 16 service, applies migrations, verifies
identity, sets the marker only on the fresh test database and tests rejection
of an unmarked database before restoring its marker. Read
[the workflow](https://github.com/harishkamathuk/signalforge/blob/develop/.github/workflows/ci.yml)
and [migration tests](https://github.com/harishkamathuk/signalforge/blob/develop/tests/integration/persistence/test_migrations.py)
for the executable contract. Do not set the opt-in globally, mark an existing
database as disposable, bypass a guard, or copy destructive commands into a
development or operational environment. If a separate local disposable
environment is required, establish its isolation and approved provisioning
before running any destructive test. No database setup is required to complete
the focused contributor walkthrough.

## Prepare a focused PR

Start a feature branch only for agreed work. Consult the
[contribution entry point](https://github.com/harishkamathuk/signalforge/blob/develop/CONTRIBUTING.md)
and DoD for scope, review and merge rules. Record the base and candidate
revision, changed contracts, actual commands and outcomes, failure handling
and outstanding reviews. Link the issue and relevant ADRs/specifications.
Use Google-style docstrings and rationale comments where required. Update the
[changelog](https://github.com/harishkamathuk/signalforge/blob/develop/CHANGELOG.md)
for material changes; do not invent release history.

A green test suite does not replace adversarial review. Escalate material
changes to strategy semantics, capital exposure, execution, persistence,
recovery, auditability or destructive/high-impact interfaces. Do not silently
expand scope or claim approval to merge.

## Troubleshooting and evidence hygiene

- Wrong interpreter or missing launcher: check `python --version`,
  `command -v signalforge` and activate the intended venv; reinstall in it
  if needed. Do not overwrite a working operational environment.
- Missing tool or PyArrow: check the installed extras and reinstall the
  documented development extras in the isolated environment.
- Missing fixture: run from the repository root and check the checkout.
  Do not substitute external data.
- Database-related failure: inspect the prerequisite and database identity;
  never bypass a guard or reset an existing database.
- Build or test failure: record the first failing command, relevant sanitized
  output and revision; do not hide failures or unexplained skips.

The repository ignores .venv, .env and .env.* (except the tracked .env.example)
and .signalforge-data/. Use isolated temporary output paths or approved local
storage. Ignore rules do not protect secrets, undo prior commits, or prevent
accidental disclosure. Keep operational credentials, raw market data, private
economics, database contents and unsanitized logs outside public Git and CI
artifacts. Preserve small deterministic public fixtures. Do not start PAPER
or access protected research as part of contributor setup.

Report suspected vulnerabilities privately using the
[Security Policy](https://github.com/harishkamathuk/signalforge/blob/develop/SECURITY.md).
The current licence decision retains the absence of an explicit project licence.
Seek owner clarification for permission questions.
