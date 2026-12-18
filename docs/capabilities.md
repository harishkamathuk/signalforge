# Capability reference

SignalForge is a developer preview. This page describes software availability and the limits of its evidence. Pinned links retain the revision audited for each capability. Many core claims cite `da4fba3b8b2031e28f6fef5ea99d3a9e675e287a`. Later changes have their own acceptance records. See [documentation provenance](documentation-maintenance.md#record-build-and-claim-provenance) for the distinction between package version, build revision and capability evidence.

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

Restricted owner-local inspection; the integrated Explorer has fictional chart support and an accepted standing LOCAL IS single-decision inspection implementation. The owner reported authentic chart and ordinary restart success; this is not independent host verification or general study browsing. Routine viewing reuses accepted qualification and registered saved inspection data without a fresh per-view grant or protected attempt. Original scientific controls remain binding.

Evidence: [fictional implementation](https://github.com/harishkamathuk/signalforge/pull/351), [standing LOCAL inspection contract](engineering/sf335-standing-local-inspection-v1.md), [owner-reported operation](https://github.com/harishkamathuk/signalforge/issues/335#issuecomment-7651093425) and [engineering FIN](https://github.com/harishkamathuk/signalforge/issues/335#issuecomment-7651191979).

### Research workstation direction

Atlas is the approved primary research workstation direction, not an accepted integrated deployment. The existing Explorer remains the reference and fallback until separately accepted authentic cutover. The standalone API is the frontend access boundary; PostgreSQL remains persistence authority and browser database access is excluded.

[Product decision](https://github.com/harishkamathuk/signalforge/issues/335#issuecomment-7671410436); [consolidation sequencing](https://github.com/harishkamathuk/signalforge/issues/374#issuecomment-7673826528). Atlas baseline acceptance and freeze precede gated consolidation, then a representative integrated vertical slice. Bounded chart retrieval ([SF-367](https://github.com/harishkamathuk/signalforge/issues/367)) has a fictional implementation candidate as described below; workflow persistence ([SF-368](https://github.com/harishkamathuk/signalforge/issues/368)) is planned; further database operations qualification ([SF-369](https://github.com/harishkamathuk/signalforge/issues/369)) remains outstanding. Legacy retirement ([SF-373](https://github.com/harishkamathuk/signalforge/issues/373)) is deferred.

### Local research inventory

Restricted operator implementation, accepted against fictional integration evidence.
[ADR-012](architecture/decisions/ADR-012-local-postgresql-research-persistence.md) and [SF-364](https://github.com/harishkamathuk/signalforge/issues/364) establish the accepted categorical persistence foundation (migration 0011); SF-365 adds qualification and provenance controls (migration 0012).
SF-365 imports the existing qualified IS categorical cohort into PostgreSQL,
with immutable provenance, canonical qualification authority and recoverable
publication. Initial authentic owner-local import and reconciliation succeeded
([owner-reported evidence](https://github.com/harishkamathuk/signalforge/issues/365#issuecomment-7662054593));
SF-365 is closed. This is not direct independent host verification or proof
of authentic rebuild/restore readiness. Remaining
[SF-369 operations](https://github.com/harishkamathuk/signalforge/issues/369)
and SF-366 LOCAL API integration remain separately gated.
The importer itself provides no financial outcomes or new historical execution.
See the [local inventory recovery contract](engineering/sf365-inventory-recovery.md)
and [independent acceptance](https://github.com/harishkamathuk/signalforge/pull/370#pullrequestreview-6315541608).

### Standalone research query API

Restricted operator implementation; categorical v1 contract accepted against
fictional PostgreSQL integration evidence. One registered IS study per process,
with read-only inventory, decision browsing and detail, independent scenario
categories and qualification-aware denial. Categorical v1 itself provides no
chart retrieval or economics. Neither API version reopens original evidence
or executes new historical research. Authentic deployment
and restricted-reader integration remain separate LOCAL acceptance gates.

Evidence: [SF-366 contract](engineering/sf366-research-api-v1.md),
[independent engineering acceptance](https://github.com/harishkamathuk/signalforge/pull/375#pullrequestreview-6320106016)
[Atlas wire acceptance](https://github.com/harishkamathuk/signalforge/pull/375#issuecomment-7673663138) and [engineering FIN](https://github.com/harishkamathuk/signalforge/issues/366#issuecomment-7674118228). SF-366 remains open for applicable LOCAL acceptance.

### Backtest Atlas — bounded saved chart candidate

SF-335 Checkpoint A connected fictional categorical integration was accepted
in [PR380](https://github.com/harishkamathuk/signalforge/pull/380).
The [SF-367 Checkpoint B contract](engineering/sf367-minimum-chart-v1.md)
adds a separate v2 capability and selected-decision chart read, three additive
PostgreSQL tables and four saved modeled lanes. The implementation candidate
in [PR382](https://github.com/harishkamathuk/signalforge/pull/382) has fictional
engineering verification at
[revision fe9b4ef](https://github.com/harishkamathuk/signalforge/actions/runs/49968639070).
Checkpoint B [FIN completed](https://github.com/harishkamathuk/signalforge/issues/367#issuecomment-7797084380)
at develop `41cacb6c0fde4eefe75dd7ab1b064886cd79b5ee`.
[SF-369 owner decision](https://github.com/harishkamathuk/signalforge/issues/369#issuecomment-7833632891)
permits ordinary owner browsers through a verified owner-only private HTTPS
gateway to loopback Atlas. The bounded access amendment has separate REV/FIN;
authentic LOCAL topology, publication and owner acceptance remain unverified. No gross modeled R, observed fills, new historical
execution, authentic availability or trading authority follows.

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

Specialist historical studies require their own approved specifications, source qualification, validation and disclosure gates. This page grants no protected-data access or research execution authority. Private research results remain outside public documentation. [SF-308](https://github.com/harishkamathuk/signalforge/issues/308) is closed; its scientific restrictions remain binding: G6 consumed, OOS sealed, UNKNOWN is not PASS, T09b UNPROVEN_NOT_PASS and `execution_valid=false`. Standing LOCAL inspection is not authority for historical execution, permit reuse, G6 retry, external disclosure or PAPER/live trading. [Private reporting](https://github.com/harishkamathuk/signalforge/issues/334) remains separately governed.

See the [documentation home](index.md) for task-based guides and the [Engineering Definition of Done](engineering-definition-of-done.md) for delivery standards.
