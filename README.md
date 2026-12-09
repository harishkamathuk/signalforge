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

The example needs a checkout of the default `develop` branch and an installed SignalForge command. Python 3.12 or later is required. If you already have a working installation, run this from the repository root:

```bash
signalforge research run --experiment examples/research/golden-experiment.json
```

### Temporary developer setup (Linux/WSL)

If you do not yet have SignalForge installed, the following candidate setup uses the full dependency set installed by continuous integration (CI) on Ubuntu with Python 3.12. It installs extra development, documentation and research tools; it is not the minimal trader installation.

```bash
git clone https://github.com/harishkamathuk/signalforge.git
cd signalforge
git switch develop
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev,docs,research]'
signalforge research run --experiment examples/research/golden-experiment.json
```

This developer setup is not an independently verified clean-room installation tutorial. The minimal dependency set, environment requirements and onboarding time remain to be verified in [#339](https://github.com/harishkamathuk/signalforge/issues/339). The supplied example uses repository fixtures rather than private data or live market input. Do not configure broker credentials for this example.

See the [Research CLI guide](docs/research-cli.md) for the experiment format, output and error handling.

## Understanding the results

The golden experiment uses two fictional NSE-style instruments with identical synthetic inputs (302 events each over four sessions). Existing automated tests assert these results:

| Metric | Expected fixture result |
| --- | --- |
| Completed simulated trades | 2 |
| Winning simulated trades | 2 |
| Aggregate gross P&L | 4 |
| Average realised R | Approximately 0.667 |
| Profit factor | Undefined (no losing trades) |

R expresses a trade's realised outcome relative to its initial risk. Gross P&L excludes brokerage, taxes and other trading costs. The command writes machine-readable JSON to the terminal, not a graphical report. Find the following fields inside the `analytics` object. This is an expected excerpt derived from the tests and serializer, not a newly captured execution:

```json
{
  "analytics": {
    "realised_trade_count": 2,
    "wins": 2,
    "gross_pnl": "4",
    "expectancy_r": "0.6666666666666666666666666667",
    "profit_factor": null
  }
}
```

Decimal economic values are strings; `null` means undefined. The complete result also includes experiment, dataset, run and trade identities so equivalent inputs can be compared reproducibly.

These are synthetic test expectations, not observed market returns, independent instrument performance, portfolio diversification or evidence of profitability. See [metric definitions](docs/api/research-orchestration.md) and the [golden reproducibility test](tests/integration/research/test_research_cli_golden.py).

## Supported strategies

| Strategy | Status |
| --- | --- |
| `intraday_momentum_v1 / 1.0.0` | Versioned initial NSE strategy; completed five-minute candles |
| `rsi_mean_reversion_v1 / 1.0.0` | [Experimental reference](docs/strategies/rsi-mean-reversion-v1.md) |
| `btc_momentum_baseline_v0 / 0.1.0-experimental` | [Experimental BTCUSD research](docs/strategies/btc-momentum-baseline-v0.md); no live-capital or Delta paper-trading approval |

The example evaluates a long-only momentum continuation hypothesis. With the default configuration, a completed five-minute candle must satisfy EMA20 > EMA50 (exponential moving averages), RSI14 between 58 and 65 inclusive (relative strength index), ADX14 > 22 (average directional index), and close > EMA9. MACD (moving average convergence/divergence) is diagnostic only. For an actionable signal, the raw entry trigger is the signal close multiplied by 1.001, rounded upward to a valid exchange tick; the initial stop is the signal-candle low and the raw target is the simulated entry fill plus 1.5 times initial risk. Warm-up, session, validity and safety checks also apply. This overview is not a normative specification or an instruction to trade.

See the [versioned configuration](signalforge/config/strategy_v1.py), [strategy policy](signalforge/runtime/strategy_v1.py) and [decision evaluator](signalforge/runtime/strategy_evaluator.py) for the exact implemented rules. Strategy rules remain version-controlled. See the [strategy runtime boundary](docs/architecture/decisions/ADR-008-strategy-runtime-boundary.md) and [replay configuration](docs/replay-cli.md). Registration does not imply support in every execution mode.

## How SignalForge works

SignalForge is one Python application organised into separate components: market-data adapters provide inputs, the engine constructs completed candles and indicators, registered strategy code evaluates opportunities, and the runtime manages lifecycle, simulated execution and recovery. Research and paper trading (PAPER) share authoritative strategy logic where practical, while historical open, high, low, close and volume (OHLCV) modelling has a separate evidence boundary.

See [architecture decisions](docs/architecture/decisions/) and [historical execution semantics](docs/architecture/decisions/ADR-011-historical-execution-and-ambiguity-semantics.md). Architecture decision records (ADRs) 001 through 007 are reconstructed historical references; ADR-008 onward is the formal Git-native ADR series. Historical references do not override later accepted specifications or contracts.

## Documentation

- [Documentation home](docs/index.md): choose a guide by task.
- [Capability reference](docs/capabilities.md): availability, evidence and limitations.
- [Replay CLI](docs/replay-cli.md) and [Research CLI](docs/research-cli.md): historical inputs and outputs.
- [Live PAPER operator](docs/live-paper-operations.md): prerequisites and operational restrictions.
- [Engineering Definition of Done](docs/engineering-definition-of-done.md) and [Python documentation standard](docs/python-documentation-standard.md): development requirements.

Build documentation locally in the development environment with `mkdocs build --strict` or browse with `mkdocs serve`.

## Contributing

Use feature branches and pull requests into `develop`. The repository convention reserves `main` for stable/released code, with `release/*` and `hotfix/*` for their respective purposes; this convention is not proof that a stable release exists.

Follow the engineering Definition of Done, including tests, adversarial review and durable evidence. See [persistence development](docs/persistence-development.md) and [local agent output handoff](docs/operations/local-execution-handoff.md) where applicable.

Never commit credentials, tokens, private keys, secret environment files, account-specific configuration or large raw market datasets. Keep small deterministic test fixtures version-controlled. Private research results and protected evidence do not belong in public documentation or CI artifacts.

## Project status and limitations

The current development package version is `0.0.0`. Treat `develop` as a developer preview, not a production-ready release. The multi-instrument research harness runs independent backtests, not a portfolio-capital simulation. Historical bar models are hypothetical and do not establish observed fills. Live PAPER is restricted to one configured NSE cash equity and the accepted NSE strategy; it does not place broker orders. The [Backtest Explorer](https://github.com/harishkamathuk/signalforge/issues/335) is planned.

Strategy semantics, completed-candle ordering, reproducibility, recovery and auditability are first-class requirements. Successful software tests do not establish scientific qualification or trading readiness.

## Licensing status

The repository is publicly accessible. No root LICENSE file was found at the audited revision; do not assume an open-source licence or permission to redistribute. Licence selection remains an owner decision.
