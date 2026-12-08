# Capability reference

This page describes software availability, not approval to trade. Evidence links identify the audited development revision `da4fba3b8b2031e28f6fef5ea99d3a9e675e287a`; the documentation describes that baseline, not an independently qualified release.

## How to read the status

- **Implemented:** code and relevant engineering evidence exist; this is not a profitability claim.
- **Experimental/reference:** versioned strategy or research implementation, not approved for real capital.
- **Restricted operator:** functionality requires the documented environment, inputs and safety checks.
- **Specialist research:** internal research interfaces with specific evidence and authorisation boundaries, not a general self-service CLI.
- **Planned/unavailable:** not an accepted user capability.

NSE means National Stock Exchange of India; PAPER means simulated trading using market data without placing broker orders. OHLCV means open, high, low, close and volume.

## Framework capabilities

### Historical event replay

Implemented; single security, in-memory, deterministic JSON summary.

Evidence: [Replay guide](replay-cli.md); [CLI](https://github.com/harishkamathuk/signalforge/blob/da4fba3b8b2031e28f6fef5ea99d3a9e675e287a/signalforge/cli.py); [tests](https://github.com/harishkamathuk/signalforge/blob/da4fba3b8b2031e28f6fef5ea99d3a9e675e287a/tests/unit/test_cli.py)

### Multi-instrument backtests

Implemented; explicit universe of independent backtests, not shared portfolio capital, ranking or optimisation.

Evidence: [Research guide](research-cli.md); [command](https://github.com/harishkamathuk/signalforge/blob/da4fba3b8b2031e28f6fef5ea99d3a9e675e287a/signalforge/research/command.py); [tests](https://github.com/harishkamathuk/signalforge/blob/da4fba3b8b2031e28f6fef5ea99d3a9e675e287a/tests/integration/research/test_research_orchestrator.py)

### Indicators and strategy evaluation

Implemented; completed-candle readings and readiness, strategy-specific evaluation via typed contracts.

Evidence: [Indicator API](api/indicators.md); [ADR-008](architecture/decisions/ADR-008-strategy-runtime-boundary.md); [tests](https://github.com/harishkamathuk/signalforge/blob/da4fba3b8b2031e28f6fef5ea99d3a9e675e287a/tests/unit/domain/test_indicators.py)

### Strategy registration and configuration

Implemented; explicit ID/version and typed parameters, not an executable strategy DSL.

Evidence: [registry](https://github.com/harishkamathuk/signalforge/blob/da4fba3b8b2031e28f6fef5ea99d3a9e675e287a/signalforge/config/strategy_registry.py); [configuration tests](https://github.com/harishkamathuk/signalforge/blob/da4fba3b8b2031e28f6fef5ea99d3a9e675e287a/tests/unit/test_cli.py)

### Research analytics and provenance

Implemented; deterministic identities and gross descriptive metrics. No after-cost profitability claim.

Evidence: [Analytics API](api/research-orchestration.md); [assertions](https://github.com/harishkamathuk/signalforge/blob/da4fba3b8b2031e28f6fef5ea99d3a9e675e287a/tests/unit/research/test_research_command.py); [golden test](https://github.com/harishkamathuk/signalforge/blob/da4fba3b8b2031e28f6fef5ea99d3a9e675e287a/tests/integration/research/test_research_cli_golden.py)

### PostgreSQL persistence and recovery

Implemented; requires dedicated database and explicit migrations for database-backed operations. Unresolved recovery conditions must not be guessed.

Evidence: [Persistence guide](persistence-development.md); [recovery tests](https://github.com/harishkamathuk/signalforge/blob/da4fba3b8b2031e28f6fef5ea99d3a9e675e287a/tests/integration/runtime/test_m7_recovery_golden.py)

### Historical OHLCV and scenario modelling

Specialist research; separate from event replay and PAPER. Bar reachability is not observed intrabar chronology; modelled paths are hypothetical, ambiguity and evidence limitations remain material.

Evidence: [Historical execution](api/historical-execution.md); [Scenario API](api/scenario-research.md); [implementation](https://github.com/harishkamathuk/signalforge/blob/da4fba3b8b2031e28f6fef5ea99d3a9e675e287a/signalforge/research/scenario_execution.py)

### OpenAlgo integration

Restricted operator; authenticated market-data and preflight boundary, not broker-order execution.

Evidence: [Integration guide](openalgo-integration.md); [operator implementation](https://github.com/harishkamathuk/signalforge/blob/da4fba3b8b2031e28f6fef5ea99d3a9e675e287a/signalforge/live_paper.py); [tests](https://github.com/harishkamathuk/signalforge/blob/da4fba3b8b2031e28f6fef5ea99d3a9e675e287a/tests/unit/test_live_paper.py)

### Live PAPER operation

Restricted operator; one configured NSE cash equity, accepted NSE strategy, prepared indicator state, PostgreSQL and active OpenAlgo session. No broker orders.

Evidence: [Operator guide](live-paper-operations.md); [CLI boundary tests](https://github.com/harishkamathuk/signalforge/blob/da4fba3b8b2031e28f6fef5ea99d3a9e675e287a/tests/unit/test_cli.py); [operator tests](https://github.com/harishkamathuk/signalforge/blob/da4fba3b8b2031e28f6fef5ea99d3a9e675e287a/tests/unit/test_live_paper.py)

### Backtest Explorer

Planned; do not assume availability.

Evidence: [Issue #335](https://github.com/harishkamathuk/signalforge/issues/335)

### Live broker order execution

Unavailable through the documented PAPER operator; no real-capital approval implied.

Evidence: [Operator limitations](live-paper-operations.md); [no live broker switch test](https://github.com/harishkamathuk/signalforge/blob/da4fba3b8b2031e28f6fef5ea99d3a9e675e287a/tests/unit/test_cli.py)


## Strategy availability

### `intraday_momentum_v1 / 1.0.0`

Versioned initial NSE strategy; long-only, completed five-minute candles. Supported by the synthetic research example and restricted PAPER operator.

Evidence: [typed configuration](https://github.com/harishkamathuk/signalforge/blob/da4fba3b8b2031e28f6fef5ea99d3a9e675e287a/signalforge/config/strategy_v1.py); [Replay guide](replay-cli.md); [golden test](https://github.com/harishkamathuk/signalforge/blob/da4fba3b8b2031e28f6fef5ea99d3a9e675e287a/tests/unit/research/test_research_command.py)

### `rsi_mean_reversion_v1 / 1.0.0`

Experimental reference used to exercise shared strategy boundaries; not approved for live capital.

Evidence: [Reference specification](strategies/rsi-mean-reversion-v1.md); [reference replay test](https://github.com/harishkamathuk/signalforge/blob/da4fba3b8b2031e28f6fef5ea99d3a9e675e287a/tests/unit/test_cli.py)

### `btc_momentum_baseline_v0 / 0.1.0-experimental`

Experimental Delta Exchange India BTCUSD perpetual research; no Delta PAPER or live-capital approval. Registration does not imply compatibility with every CLI or runtime mode.

Evidence: [Normative specification](strategies/btc-momentum-baseline-v0.md); [registry](https://github.com/harishkamathuk/signalforge/blob/da4fba3b8b2031e28f6fef5ea99d3a9e675e287a/signalforge/config/strategy_registry.py)


## Research and operational boundaries

The supplied golden experiment exercises deterministic infrastructure with synthetic inputs. Its two instruments have identical fixture contents, so their results are not independent market evidence. Gross metrics exclude costs; hypothetical OHLCV paths are not observed fills. Do not infer net profitability or execution validity from simulated outcomes.

Specialist historical studies require their own approved specifications, source qualification, validation and disclosure gates. This page grants no protected-data access or research execution authority. Private research results remain outside public documentation.

See the [documentation home](index.md) for task-based guides and the [Engineering Definition of Done](engineering-definition-of-done.md) for delivery standards.
