# SignalForge documentation

SignalForge is a Python framework for reproducible trading strategy research, backtesting and paper trading. Choose a guide based on what you want to accomplish.

## Start here

Start with [Getting Started](getting-started.md) to install SignalForge and run your first synthetic backtest. See the [capability reference](capabilities.md) for current availability and limitations.

## Traders and researchers

Start with the [Trader and Research Guide](trader-research-guide.md) to choose a workflow, compare two synthetic runs and interpret a trade.

- [Replay CLI](replay-cli.md): replay historical market events.
- [Research CLI](research-cli.md): run an explicit multi-instrument experiment and understand gross metrics.
- [Research orchestration and analytics](api/research-orchestration.md): metric definitions and provenance.
- [RSI reference strategy](strategies/rsi-mean-reversion-v1.md) and [BTC experimental strategy](strategies/btc-momentum-baseline-v0.md): versioned rules and restrictions.
- [Historical bar execution](api/historical-execution.md) and [scenario research](api/scenario-research.md): specialist hypothetical modelling and evidence boundaries.

For the approved research workstation direction and its current limitations, see [capabilities](capabilities.md#research-workstation-direction), [research persistence (ADR-012)](architecture/decisions/ADR-012-local-postgresql-research-persistence.md), [standing LOCAL inspection](engineering/sf335-standing-local-inspection-v1.md), [inventory recovery](engineering/sf365-inventory-recovery.md) and the [Research API v1 contract](engineering/sf366-research-api-v1.md). These specialist contracts are not general user deployment instructions.

Synthetic examples demonstrate software behaviour, not profitability or suitability for real capital. Specialist research requires separate qualification and authorisation.

## Operators

Start with the [Operator Guide](operator-guide.md) to check PAPER readiness, monitoring and recovery boundaries before using the runbook.

- [Live PAPER operator](live-paper-operations.md): prerequisites, preparation, startup, recovery and shutdown for one configured NSE cash equity.
- [OpenAlgo integration](openalgo-integration.md): market-data connection and safety boundary.

The documented PAPER workflow does not place broker orders.

## Developers and contributors

Start with the [Contributor Guide](contributor-guide.md) for development setup, reference-strategy orientation and validation. See the [contribution entry point](https://github.com/harishkamathuk/signalforge/blob/develop/CONTRIBUTING.md) for the PR workflow.

- [Engineering Definition of Done](engineering-definition-of-done.md): implementation and review gates.
- [Python Documentation Standard](python-documentation-standard.md): source documentation requirements.
- [Persistence development](persistence-development.md): dedicated PostgreSQL environment and migrations.
- [Strategy runtime boundary](architecture/decisions/ADR-008-strategy-runtime-boundary.md): strategy extension architecture.
- [Strategy registry](api/strategy-registry.md) and [indicator API](api/indicators.md): typed interfaces.

## Technical reference

Use the navigation for architecture decisions, validation material and generated Python API documentation. Canonical architecture decisions remain under `docs/architecture/decisions/`; ADR-001 through ADR-007 are historical references and ADR-008 onward is the formal Git-native series. Generated API pages complement source code, tests, ADRs and normative specifications rather than replacing them.

## Project information

- [Contributing](https://github.com/harishkamathuk/signalforge/blob/develop/CONTRIBUTING.md) for the contribution workflow.
- [Changelog](https://github.com/harishkamathuk/signalforge/blob/develop/CHANGELOG.md) for unreleased changes.
- [Security policy](https://github.com/harishkamathuk/signalforge/blob/develop/SECURITY.md) for private vulnerability reporting.
- [Documentation maintenance](documentation-maintenance.md) for local builds, quality checks and publication approval.

SignalForge is a developer preview. The current development package version is
`0.0.0`. Record the exact source revision separately when building the site.
The [capability reference](capabilities.md) links evidence for individual claims.
