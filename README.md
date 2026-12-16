# SignalForge

SignalForge is a Python framework for reproducible trading strategy research, backtesting and paper trading. It began with intraday equities on India's National Stock Exchange (NSE) and also contains experimental BTCUSD research components.

## What can I do today?

- Replay historical market events for one configured security.
- Run independent backtests across an explicitly selected set of instruments.
- Inspect simulated trades, gross performance metrics and reproducible run identities.
- Use versioned strategies and deterministic completed-candle indicators.
- Prepare and operate a restricted NSE paper-trading session using live market data, PostgreSQL and OpenAlgo.

The [capability reference](docs/capabilities.md) separates implemented features, experimental strategies, research-only interfaces and planned work. None of these features constitutes approval to trade real capital.

## First example backtest

Follow [Getting Started](docs/getting-started.md) to install SignalForge in an isolated Python environment, run the supplied synthetic research experiment and interpret the JSON output.

## Supported strategies

| Strategy | Status |
| --- | --- |
| `intraday_momentum_v1 / 1.0.0` | Versioned initial NSE strategy; completed five-minute candles |
| `rsi_mean_reversion_v1 / 1.0.0` | [Experimental reference](docs/strategies/rsi-mean-reversion-v1.md) |
| `btc_momentum_baseline_v0 / 0.1.0-experimental` | [Experimental BTCUSD research](docs/strategies/btc-momentum-baseline-v0.md); no live-capital or Delta paper-trading approval |

The example evaluates a long-only momentum continuation hypothesis. With the default configuration, a completed five-minute candle must satisfy EMA20 > EMA50 (exponential moving averages), RSI14 between 58 and 65 inclusive (relative strength index), ADX14 > 22 (average directional index), and close > EMA9. MACD (moving average convergence/divergence) is diagnostic only. For an actionable signal, the raw entry trigger is the signal close multiplied by 1.001, rounded upward to a valid exchange tick; the initial stop is the signal-candle low and the raw target is the simulated entry fill plus 1.5 times initial risk. Warm-up, session, validity and safety checks also apply. This overview is not a normative specification or an instruction to trade.

See the [versioned configuration](signalforge/config/strategy_v1.py), [strategy policy](signalforge/runtime/strategy_v1.py) and [decision evaluator](signalforge/runtime/strategy_evaluator.py) for the exact implemented rules. Strategy rules remain version-controlled. See the [strategy runtime boundary](docs/architecture/decisions/ADR-008-strategy-runtime-boundary.md) and [replay configuration](docs/replay-cli.md). Registration does not imply support in every execution mode.

## How SignalForge works

The Python research and execution engine is organised into separate components: market-data adapters provide inputs, the engine constructs completed candles and indicators, registered strategy code evaluates opportunities, and the runtime manages lifecycle, simulated execution and recovery. Research and paper trading (PAPER) share authoritative strategy logic where practical, while historical open, high, low, close and volume (OHLCV) modelling has a separate evidence boundary.

PostgreSQL provides a rebuildable, qualification-bound research inventory, distinct from operational trading state. The standalone versioned Research API provides restricted read-only categorical study and decision queries; authentic restricted-reader integration remains pending. Atlas is the approved primary research workstation direction, using the API rather than direct database access. Consolidation and integrated acceptance remain outstanding; the existing integrated Explorer remains the reference and fallback. See [ADR-012](docs/architecture/decisions/ADR-012-local-postgresql-research-persistence.md), the [Research API contract](docs/engineering/sf366-research-api-v1.md) and [product direction](https://github.com/harishkamathuk/signalforge/issues/335#issuecomment-7671410436).

See [architecture decisions](docs/architecture/decisions/) and [historical execution semantics](docs/architecture/decisions/ADR-011-historical-execution-and-ambiguity-semantics.md). Architecture decision records (ADRs) 001 through 007 are reconstructed historical references; ADR-008 onward is the formal Git-native ADR series. Historical references do not override later accepted specifications or contracts.

## Documentation

- [Documentation home](docs/index.md): choose a guide by task.
- [Capability reference](docs/capabilities.md): availability, evidence and limitations.
- [Trader and Research Guide](docs/trader-research-guide.md) for choosing a workflow, configuring an experiment and reading results.
- [Operator Guide](docs/operator-guide.md) for live PAPER prerequisites and stop conditions.
- [Replay CLI](docs/replay-cli.md) and [Research CLI](docs/research-cli.md): historical inputs and outputs.
- [Live PAPER operator](docs/live-paper-operations.md): prerequisites and operational restrictions.
- [Engineering Definition of Done](docs/engineering-definition-of-done.md) and [Python documentation standard](docs/python-documentation-standard.md): development requirements.

See [documentation maintenance](docs/documentation-maintenance.md) for the strict build, link checks, evidence and publication approval.

## Contributing

Start with [CONTRIBUTING.md](CONTRIBUTING.md) and the [Contributor Guide](docs/contributor-guide.md) for development setup, focused tests and safe repository practices. See the [changelog](CHANGELOG.md) for material development changes.

Use feature branches and pull requests into `develop`. The repository convention reserves `main` for stable/released code, with `release/*` and `hotfix/*` for their respective purposes; this convention is not proof that a stable release exists.

Follow the engineering Definition of Done, including tests, adversarial review and durable evidence. See [persistence development](docs/persistence-development.md) and [local agent output handoff](docs/operations/local-execution-handoff.md) where applicable.

Never commit credentials, tokens, private keys, secret environment files, account-specific configuration or large raw market datasets. Keep small deterministic test fixtures version-controlled. Private research results and protected evidence do not belong in public documentation or CI artifacts.

## Project status and limitations

The current development package version is `0.0.0`. Treat `develop` as a developer preview, not a production-ready release. The multi-instrument research harness runs independent backtests, not a portfolio-capital simulation. Historical bar models are hypothetical and do not establish observed fills. Live PAPER is restricted to one configured NSE cash equity and the accepted NSE strategy; it does not place broker orders. The local [Backtest Explorer](docs/capabilities.md#backtest-explorer) supports accepted standing owner-private IS inspection of one registered selected decision, with owner-reported authentic chart and restart evidence. General trader availability and authentic Atlas integration remain unestablished.

Strategy semantics, completed-candle ordering, reproducibility, recovery and auditability are first-class requirements. Successful software tests do not establish scientific qualification or trading readiness.

## Licensing status

The repository is publicly accessible. No root LICENSE file was found at the audited revision; do not assume an open-source licence or permission to redistribute. Licence selection remains an owner decision.
