# Operator Guide

Live PAPER uses live market data for a simulated trading session and records
the simulated lifecycle in SignalForge. It places no broker orders and conveys
no authority to trade real capital. Use [Getting Started](getting-started.md) for
the offline example and the [capability reference](capabilities.md#live-paper-operation)
for current availability.

## Local research inventory (separate from PAPER)

The restricted SF-365 importer and recovery workflow is documented in the
[local inventory recovery contract](engineering/sf365-inventory-recovery.md).
It is not a trading session or a new backtest. Do not perform an authentic
import until applicable SF-369 readiness and owner-local authority are established.

## Standalone research query API (separate from PAPER)

The [SF-366 versioned contract](engineering/sf366-research-api-v1.md) describes
standalone loopback startup, private server-side credentials, study identity,
read-only operations and fail-closed qualification checks. Fictional acceptance
is not authentic deployment readiness. Use a restricted reader and canonical
local authority only after applicable LOCAL prerequisites and owner authority
are established. Atlas integration is separately governed by SF-335; never
expose credentials or private research to a browser bundle or hosted service.

## Bounded saved-chart inspection (separate from PAPER)

The [SF-367 minimum chart contract](engineering/sf367-minimum-chart-v1.md)
extends the service with a separate v2 chart capability and exact
study/decision chart read. Existing v1 categorical disclosures remain unchanged.
The chart presents observed source candles and saved modeled lane values;
gross modeled R is withheld. A missing eligible chart is NOT_PERSISTED,
not a reconstructed result. Unsupported or censored decisions have no chart.

See the [Atlas application instructions](https://github.com/harishkamathuk/signalforge/blob/develop/apps/backtest-atlas/README.md)
for the guarded fictional verification command and local production browser
configuration. The authentic chart publisher (`scripts/sf367_chart.py`)
is only for the existing canonical registration, under separate SF-369
readiness and [conditional owner authority](https://github.com/harishkamathuk/signalforge/issues/369#issuecomment-7833632891).
Do not migrate, publish or start an authentic session until the access amendment
is accepted and merged and harmless tests verify the private topology. Keep
credentials server-side and Atlas, API and database listeners loopback-only.
Use ordinary owner-controlled browsers through verified owner-only Tailscale
Serve HTTPS; no Funnel, public/LAN exposure or direct remote service access.
Configure the exact server-side browser origin and verify actual proxy Host/
Origin handling, non-owner denial and no external application evidence traffic.
Dedicated browser/blanket outbound isolation is no longer required. Refer to
the SF367 contract for the remaining DB, publication and owner-acceptance gates.

## Before the session

Operate only within the approved session and access arrangements. The current
runner supports **one configured NSE cash equity** and
**`intraday_momentum_v1 / 1.0.0`**. It requires all of the following.

- Reachable PostgreSQL with the required schema and authorised access.
- Configured OpenAlgo and an active broker session for market data. OpenAlgo
  manages broker credentials. Keep secrets out of the command configuration and
  shared logs.
- Exact NSE cash-equity identity and valid instrument and tick reference data
  for the current trading date.
- A suitable prepared indicator checkpoint through the last completed five-minute
  candle of the immediately preceding NSE trading session, and compatible durable
  recovery state with no unresolved reconciliation from a prior run.

Follow the [PAPER runbook](live-paper-operations.md#prerequisites) for exact settings
and timing. The [OpenAlgo guide](openalgo-integration.md#startup-preflight) explains
provider readiness and the [persistence guide](persistence-development.md#schema-lifecycle)
explains schema management.

## Prepare, validate and activate

The runbook uses two commands with the same non-secret configuration. These are
references for an authorised operator.

```bash
signalforge prepare-session --config path/to/live-paper.json
signalforge live-paper --config path/to/live-paper.json
```

Prepare ahead of the session. Preparation verifies an existing suitable checkpoint
or establishes one using validated, completed historical candles. It requires
trustworthy continuity and sufficient warm-up (250 completed regular-session
candles for Strategy V1). This history prepares indicators without running historical
strategy or lifecycle decisions. Missing or unprovable history is a stop condition.
[Indicator preparation](live-paper-operations.md#pre-session-indicator-preparation)

Start the runner pre-session so it can validate configuration, PostgreSQL,
read-only OpenAlgo readiness, instrument and tick reference data, durable recovery
and checkpoint suitability before subscribing. On a valid NSE session it waits
for the regular 09:15 IST opening boundary. Missing, stale, incompatible or
untrustworthy prepared state is rejected. The runner fetches no history implicitly
to repair it, and a fresh start after the activation boundary fails closed.
[Startup and timing](live-paper-operations.md#startup-phases)

## Monitor the session

Watch the structured JSON lines for validated startup, activation, feed state,
completed candles, strategy decisions, lifecycle changes, reconciliation and
shutdown. Follow the runbook's exit code and final state together. An OPEN
compulsory exit requires a qualifying observed market price at or after the exit
boundary. The clock alone supplies no fill price. [Logs and runtime behaviour](live-paper-operations.md#structured-logs)

## Stop and reconcile

If startup fails, resolve the reported prerequisite via the runbook before
activation. If the process reports reconciliation required, contradictory durable
state, unproven continuity or a runtime failure, stop and follow the documented
recovery process. Preserve the last trusted state and relevant logs. Do not
edit checkpoints, backfill guessed observations, infer exits or trigger prices
from the first quote after a gap, or repeatedly restart to force continuation.

An ARMED setup or OPEN trade can remain unresolved. Hydrating recovered state
proves only what was durably recorded. An already resumable run stops for
reconciliation before market processing. Unproved chronology blocks
price-sensitive continuation. Escalate unresolved evidence or recovery to the
responsible operator or maintainer under the documented reconciliation boundary.
[ADR-009 recovery contract](architecture/decisions/ADR-009-live-market-data-continuity-reconciliation-boundary.md#restart-behaviour) · [Runbook exit codes](live-paper-operations.md#exit-codes)

Use Ctrl+C (SIGINT) or SIGTERM for cooperative shutdown between runtime steps.
Check the reported lifecycle and continuity state. Shutdown attempts to close
the feed and leaves ARMED or OPEN state for the documented recovery process.
It does not flush a forming candle as authoritative or automatically close a
trade. [Runbook shutdown](live-paper-operations.md#shutdown)
