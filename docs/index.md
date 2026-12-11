# SignalForge documentation

SignalForge is a Python framework for reproducible trading strategy research, backtesting and paper trading. Choose a guide based on what you want to accomplish.

## New users

Start with [Getting Started](getting-started.md) to install SignalForge and run your first synthetic backtest. See the [capability reference](capabilities.md) for current availability and limitations.

## Traders and researchers

Start with the [Trader and Research Guide](trader-research-guide.md) to choose a workflow, compare two synthetic runs and interpret a trade.

- [Replay CLI](replay-cli.md): replay historical market events.
- [Research CLI](research-cli.md): run an explicit multi-instrument experiment and understand gross metrics.
- [Research orchestration and analytics](api/research-orchestration.md): metric definitions and provenance.
- [RSI reference strategy](strategies/rsi-mean-reversion-v1.md) and [BTC experimental strategy](strategies/btc-momentum-baseline-v0.md): versioned rules and restrictions.
- [Historical bar execution](api/historical-execution.md) and [scenario research](api/scenario-research.md): specialist hypothetical modelling and evidence boundaries.

Synthetic examples demonstrate software behaviour, not profitability or suitability for real capital. Specialist research requires separate qualification and authorisation.

## Operators

Start with the [Operator Guide](operator-guide.md) to check PAPER readiness, monitoring and recovery boundaries before using the runbook.

- [Live PAPER operator](live-paper-operations.md): prerequisites, preparation, startup, recovery and shutdown for one configured NSE cash equity.
- [OpenAlgo integration](openalgo-integration.md): market-data connection and safety boundary.
- [Persistence development](persistence-development.md): dedicated PostgreSQL environment and migrations.

The documented PAPER workflow does not place broker orders.

## Developers and contributors

Start with the [Contributor Guide](contributor-guide.md) for development setup, reference-strategy orientation and validation. See the [contribution entry point](https://github.com/harishkamathuk/signalforge/blob/develop/CONTRIBUTING.md) for the PR workflow.

- [Engineering Definition of Done](engineering-definition-of-done.md): implementation and review gates.
- [Python Documentation Standard](python-documentation-standard.md): source documentation requirements.
- [Strategy runtime boundary](architecture/decisions/ADR-008-strategy-runtime-boundary.md): strategy extension architecture.
- [Strategy registry](api/strategy-registry.md) and [indicator API](api/indicators.md): typed interfaces.

## Technical reference

Use the navigation for architecture decisions, validation material and generated Python API documentation. Canonical architecture decisions remain under `docs/architecture/decisions/`; ADR-001 through ADR-007 are historical references and ADR-008 onward is the formal Git-native series. Generated API pages complement source code, tests, ADRs and normative specifications rather than replacing them.

## Build documentation locally

From the repository root in an appropriate Python environment:

```bash
python -m pip install -e '.[docs]'
mkdocs build --strict
mkdocs serve
```

The documentation combines human-maintained guides with API reference generated from source docstrings and type signatures using MkDocs and mkdocstrings.
