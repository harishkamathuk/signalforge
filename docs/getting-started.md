# Getting Started

Install SignalForge and run a simulated backtest using the synthetic files included
in the repository. The example shows how to run a reproducible experiment and read
its JSON results.

## Prerequisites

- A Linux terminal running Bash and Git.
- Python 3.12 with `venv` and pip support. Check that `python3.12 --version` works.
  If your distribution packages virtual environment support separately, install
  the matching Python 3.12 venv package.
- Internet access to GitHub and to a Python package index such as PyPI.

SignalForge declares Python 3.12 or later. This procedure was tested on
Debian 13 (x86-64) with Python 3.12.14. WSL, native Windows and macOS are
unverified for this procedure.

## Install SignalForge

Run these commands in Bash.

```bash
git clone https://github.com/harishkamathuk/signalforge.git
cd signalforge
git switch develop
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install .
signalforge --help
```

The regular package install is sufficient for this JSON example. It installs
the declared dependencies, including the PostgreSQL client library. The example
runs in memory without a database server, migrations, OpenAlgo, broker
configuration, credentials or private data. Editable installation and the
`research`, `dev` and `docs` extras are optional for this walkthrough.

## Run the example

Stay in the repository root with the virtual environment active.

```bash
signalforge research run --experiment examples/research/golden-experiment.json
```

The command writes one compact JSON object to standard output. To save it in
the current directory and view a formatted copy, run the following commands.
The redirect replaces any existing `golden-result.json`.

```bash
signalforge research run --experiment examples/research/golden-experiment.json > golden-result.json
python -m json.tool golden-result.json
```

## Read the result

The experiment runs `intraday_momentum_v1 / 1.0.0` for two fictional NSE-style
instruments, `NSE:AAA` and `NSE:BBB`. Each processes 302 synthetic events over
four trading sessions and closes one simulated trade. The identical input
files repeat the same synthetic scenario, so they provide no independent market
observations.

The output includes run and input identities, individual trades and per-instrument
results. The top-level `analytics` object includes these aggregate fields.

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

| Field | Meaning |
| --- | --- |
| `realised_trade_count` | Two simulated trades closed, one per instrument. |
| `wins` | Both closed trades had positive gross P&L. |
| `gross_pnl` | The sum of realised simulated profit and loss is 4, before brokerage, taxes, exchange charges and other trading costs. |
| `expectancy_r` | The mean realised outcome is about 0.667 times initial risk. One R is the initial risk of a trade. |
| `profit_factor` | Gross profit divided by the magnitude of gross loss. There are no losing trades, so the denominator is zero and JSON represents the undefined ratio as `null`. |

Decimal economics are written as strings to preserve decimal precision when read
by clients that would otherwise parse JSON numbers as binary floating point.
The fixture demonstrates software behavior and reproducibility. Profitability,
scientific qualification, execution-valid historical results and trading
readiness require separate evidence.

## Troubleshooting

| Symptom | Recovery |
| --- | --- |
| `python3.12` is missing, or pip rejects the Python version | Install Python 3.12 with venv support. Create a fresh environment with `python3.12 -m venv` and activate it before installing. |
| `signalforge: command not found` | From the repository root, run `source .venv/bin/activate` and check `command -v signalforge`. It should resolve inside `.venv/bin`. If it is still missing, run `python -m pip install .` in the activated environment. |
| The experiment file cannot be opened | Run from the repository root and check the `--experiment` path. |
| An input fixture is missing or invalid | Use the original `nse-aaa-events.json` and `nse-bbb-events.json` from the checkout, alongside `golden-experiment.json`. Relative input paths are resolved from the experiment file's directory. |

For a missing or malformed experiment or input file, the command writes an
error to standard error and exits with a non-zero status. If you redirected
standard output, check the exit status before using the saved file.

## Next steps

- [Research CLI](research-cli.md) for the experiment format and result schema.
- [Research analytics](api/research-orchestration.md) for metric definitions.
- [Capability reference](capabilities.md) for research and operating boundaries.
