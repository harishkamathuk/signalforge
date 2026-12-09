# Trader and Research Guide

After [Getting Started](getting-started.md), use this guide to choose a workflow,
change one input in the supplied synthetic experiment, and explain what changed in
the result. See the [capability reference](capabilities.md) for availability and maturity.

## Choose a workflow

| What do you want to do? | Inputs and access | Result and boundary |
| --- | --- | --- |
| Inspect one instrument with [historical event replay](replay-cli.md) | One NSE security, replay config and timestamped market-event JSON. Implemented, runs locally in memory. | Deterministic JSON summary of decisions and lifecycle. One security per run. |
| Compare instruments with the [Research CLI](research-cli.md) | Explicit instrument list, one event file and execution configuration per instrument. Implemented, runs locally in memory. Public synthetic inputs are included. | JSON with trades, identities and gross analytics. Each instrument is backtested independently. No shared capital allocation, optimisation or stock selection. |
| Study bar-level execution assumptions with [historical bar and scenario models](api/historical-execution.md) | Canonical open, high, low, close and volume (OHLCV) bars with provenance, approved assumptions and any required admission and access. Specialist research. | Modelled or ambiguous outcomes under the selected contract. A bar does not reveal the actual price sequence or fills. [Scenario interface](api/scenario-research.md) |
| Observe a simulated session with [live PAPER](operator-guide.md) | One configured NSE cash equity, approved strategy version, prepared state, PostgreSQL and authorised OpenAlgo market data. Restricted operator workflow. | Operational logs and durable simulated lifecycle state. PAPER places no broker orders. |
| Browse opportunities visually with the [Backtest Explorer](capabilities.md#backtest-explorer) | Planned for users. The fictional prototype has a separate scope. | No accepted Explorer workflow or authentic-data access in this guide. |
| Place [broker orders](capabilities.md#live-broker-order-execution) | Unavailable through the documented PAPER workflow. | No broker orders or live-capital trading authority. |

## Choose a strategy

Specify the exact `id`, `version` and `parameters` in the strategy object.
The registry resolves the pair and validates parameters against that strategy's typed
configuration. A registered strategy still needs a compatible session policy and
execution mode. [Strategy registry](api/strategy-registry.md)

| Strategy and maturity | Where to use it |
| --- | --- |
| `intraday_momentum_v1 / 1.0.0` — versioned NSE long-only strategy | Use for the supplied synthetic experiment, NSE event replay and multi-instrument research. It is the only version accepted by the restricted NSE live PAPER runner. [Versioned configuration](https://github.com/harishkamathuk/signalforge/blob/d28f6413eb13e120a1926d9a70e0253301294203/signalforge/config/strategy_v1.py) · [Strategy boundary and economics](architecture/decisions/ADR-008-strategy-runtime-boundary.md#strategy-responsibilities) |
| `rsi_mean_reversion_v1 / 1.0.0` — experimental reference strategy | The NSE event replay and research paths exercise this version. Use it to explore the reference behaviour. The live PAPER runner accepts only the NSE momentum strategy above. [Versioned RSI reference](strategies/rsi-mean-reversion-v1.md) |
| `btc_momentum_baseline_v0 / 0.1.0-experimental` — experimental Delta Exchange India BTCUSD perpetual strategy | Use the specialist BTC historical research contracts with their continuity, data and admission requirements. The public replay and Research CLI use an NSE intraday session policy and do not provide the continuous BTC workflow. Delta PAPER and real-capital trading are outside this strategy's approval. [Versioned BTC specification](strategies/btc-momentum-baseline-v0.md) |

## Understand the inputs

Event replay and the Research CLI consume ordered observations with exchange and
receipt timestamps, a price, quantity and source provenance. A bar summarises a
period as OHLCV. If both a stop and target lie inside one bar, the bar may establish
that both prices were reachable while leaving their order unknown. Specialist models
handle ambiguity or apply explicit hypothetical paths. Keep those outcomes separate
from observed market chronology and broker executions. [Market and bar contract](architecture/decisions/ADR-010-canonical-historical-ohlcv-dataset-boundary.md) · [Historical execution and ambiguity](architecture/decisions/ADR-011-historical-execution-and-ambiguity-semantics.md)

A research experiment specifies the strategy, engine calculation version,
timezone-aware start and end, and the explicit instruments. For each instrument
it supplies a source file, fixed quantity and effective-dated tick rules. Relative
source paths are resolved beside the experiment JSON. Verify the source and its
known gaps, the instrument identity and historical metadata, price units and tick
rules, and timestamps against the applicable session. A file that parses can still
be unsuitable for research. Use the relevant source qualification and admission
contract before conducting a historical study. [Experiment format](research-cli.md#experiment-file) · [Source qualification](api/source-qualification.md)

Strategy evaluation uses completed candles. Supply sufficient eligible history
for indicator warm-up and verify readiness before interpreting an absence of signals.
Using values from unfinished candles or information unavailable at the decision
time introduces look-ahead. Choose a universe using information available at the
time to avoid selecting only survivors or today's listings.

## Run a controlled comparison

Use the installed CLI from [Getting Started](getting-started.md). In Bash, start at
the repository root with the virtual environment active. These commands use a new
temporary directory outside the checkout and keep all three fixture files together.

```bash
workdir=$(mktemp -d)
cp examples/research/{golden-experiment,nse-aaa-events,nse-bbb-events}.json "$workdir/"
python - "$workdir" <<'PY'
import json
import sys
from pathlib import Path

folder = Path(sys.argv[1])
experiment = json.loads((folder / "golden-experiment.json").read_text())
aaa, = (item for item in experiment["instruments"] if item["instrument_id"] == "NSE:AAA")
assert aaa["quantity"] == 10
aaa["quantity"] = 20
(folder / "quantity-20.json").write_text(json.dumps(experiment, indent=2) + "\n")
PY
```

Run both experiments. If either command fails, inspect stderr before reading its
output file.

```bash
signalforge research run --experiment "$workdir/golden-experiment.json" > "$workdir/baseline.json"
signalforge research run --experiment "$workdir/quantity-20.json" > "$workdir/modified.json"
python -m json.tool "$workdir/baseline.json"
python -m json.tool "$workdir/modified.json"
```

The only configuration change is `NSE:AAA` quantity **10 → 20**. `NSE:BBB`
stays at 10. The fixture data, strategy parameters, tick rules, engine version and
interval stay the same. The two instruments each process 302 events across four
sessions. Their input files contain identical synthetic data.

## Read one simulated trade

In baseline `trade_dataset`, find the row with `instrument_id` set to `NSE:AAA`.
Its associated `experiment` specifies `intraday_momentum_v1 / 1.0.0`, the
strategy configuration hash and the engine version. On 31 August 2026 the model
opened the trade at 15:00:01 IST (`opened_at`) and exited at 15:15:00 IST
(`exited_at`). The row's `exit_reason` is `forced_session_exit` under the
session policy.

| Read these fields | Baseline observation |
| --- | --- |
| `entry_price`, `quantity` | Modelled entry at 156.5 for 10 shares. |
| `stop_price`, `risk_per_share` | Stop at 156.2. Initial risk is 0.3 per share (156.5 − 156.2), or 3 for 10 shares. |
| `raw_target_price`, `tradable_target_price` | The raw target is 156.95. The target on the allowed price increment is 157. |
| `exit_price`, `state` | Modelled exit at 156.7. The trade is closed. |
| `realised_pnl`, `realised_r` | Gross profit is (156.7 − 156.5) × 10 = 2. The result is 2 ÷ 3, about 0.667 R, where one R is the trade's initial risk. |

Qualification means a completed-candle evaluation met the strategy's signal
conditions. An actionable decision also passes the evaluation guards, but a new setup is
created only if lifecycle rules permit it; an existing ARMED setup or OPEN trade
can block creation. A setup can expire or be invalidated before entry. A modelled fill
can still be rejected by position checks, for example if risk is non-positive.
An accepted entry opens a trade. A realised exit closes it. If the source ends
with a trade open, the row stays open without realised values.

In this example each instrument reports one qualification, actionable decision,
signal, trade and exit, with no open entry rejections. The trade row carries a
signal ID and fill/exit facts. It does not contain the signal's indicator snapshot,
full pre-entry timeline or a broker execution. Those details cannot be recovered
from these rows. [Trade and rejection fields](api/backtest-runner.md#trade-rows)

## Compare aggregate results

Read top-level `analytics` across both instruments and `per_instrument` for the
same measures within each instrument. These results describe the two independent
backtests.

- **Total, realised and open trades.** 2 total rows, 2 realised, 0 open in both runs. Only trades with realised P&L and R enter the realised metrics. Open rows are excluded from those denominators.
- **Wins, losses, breakeven and win rate.** Both runs have 2 positive-P&L wins, 0 losses and 0 breakeven. Wins ÷ all realised trades is `"1"` (100%). Zero-P&L trades count in the denominator, and zero realised trades yields `null`.
- **Gross profit, loss and P&L.** Gross profit adds positive realised P&L. Gross loss is the absolute magnitude of summed negative realised P&L. Gross P&L is their difference. Profit and P&L rise from `"4"` to `"6"`; gross loss is `"0"` in both.
- **Expectancy (mean realised R).** Sum realised R and divide by the number of realised trades. Both runs show `"0.6666666666666666666666666667"`. No realised trades yields `null`.
- **Profit factor.** Gross profit divided by gross loss. Both runs show `null` because the loss denominator is zero. An undefined ratio gives no evidence of exceptional profitability.
- **Maximum drawdown in R.** Largest peak-to-subsequent-trough drop in cumulative realised R, starting at zero. Trades are ordered by exit timestamp, instrument ID and research trade ID. Both runs show `"0"`. This describes the realised sequence without a portfolio equity curve or intratrade drawdown.
- **Exit distribution.** Both runs show `forced_session_exit: 2`. The distribution counts realised exits by reason.

Only AAA's gross P&L changes, from 2 to 4. Its initial risk amount also doubles
from 3 to 6 while the risk per share, entry, exit and outcome in R stay the same.
BBB's gross P&L remains 2. This illustrates the effect of the configured quantity
on this fixture. It supplies no position-sizing recommendation or estimate of
liquidity, capital requirements or risk-adjusted performance.

JSON strings preserve the canonical decimal representation for clients that
would otherwise parse JSON numbers as binary floats. JSON `null` preserves
an undefined metric. These economics are gross and omit brokerage, taxes,
exchange charges and costs beyond the existing simulation assumptions.
[Exact analytics definitions](api/research-orchestration.md#analytics)

## Check provenance before comparing runs

Compare `experiment` and `instrument_results` in the two JSON files.

| Identity | Baseline to modified |
| --- | --- |
| `experiment_id` | Changes (`443d137e…` → `f2aa3065…`). Fixed quantity is part of the execution configuration. |
| `dataset_id`, `universe_id`, strategy `config_hash` | Stay the same. The source streams and interval, instrument membership and strategy settings stay the same. |
| Each instrument's `source_id` and `runtime_run_id` | Stay the same in this comparison. The runtime ID uses strategy configuration, exact source and engine provenance under the current NSE policy. It does not include this quantity change. |
| Each instrument's `backtest_run_id` | Both change. These IDs bind the experiment ID, instrument and exact source. AAA moves from `f6d37e48…` to `ee34ffa0…`; BBB from `8827990e…` to `93b41037…` despite its unchanged trade economics. |

Use the full identifiers from JSON for comparisons. Save the exact configuration,
input provenance, software revision and output together. The deterministic
identities explain what was run. Repeating this synthetic result establishes
software reproducibility for the tested case. Two trades based on identical
fixture content provide neither independent market observations nor a statistically
meaningful sample. Assess execution assumptions and costs separately. Establish a
validation plan before inspecting outcomes, keep in-sample development separate
from out-of-sample evaluation, and use only data admitted for that study.
[Research identity contracts](api/research-contracts.md) · [Research discipline](research-cli.md#research-discipline)

## Check a rejected configuration

Create a separate invalid copy in the same temporary directory.

```bash
python - "$workdir" <<'PY'
import json
import sys
from pathlib import Path

folder = Path(sys.argv[1])
experiment = json.loads((folder / "quantity-20.json").read_text())
experiment["strategy"]["parameters"]["unknown_parameter"] = 1
(folder / "invalid.json").write_text(json.dumps(experiment, indent=2) + "\n")
PY

if signalforge research run --experiment "$workdir/invalid.json" > "$workdir/invalid-result.json" 2> "$workdir/invalid.stderr"; then
    echo "Unexpected success"
else
    printf 'Exit status: %s\n' "$?"
    cat "$workdir/invalid.stderr"
    wc -c < "$workdir/invalid-result.json"
fi
```

The command exits **1**, identifies the invalid strategy parameters and
`unknown_parameter` on stderr, and leaves **zero bytes** of result output.
Parameter validation happens before source replay. Resume with the known-good
`quantity-20.json` and discard the invalid copy and its output. If a source
file cannot be read, check the filename relative to the experiment JSON. Treat
a failed run as failed even if shell redirection created a file.
[Research CLI failure behaviour](research-cli.md#failure-behavior)

For full schemas and examples, continue with the [Research CLI](research-cli.md)
or [Replay CLI](replay-cli.md). For a separately authorised live-data session,
start with the [Operator Guide](operator-guide.md).
