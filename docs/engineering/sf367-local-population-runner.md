# SF-367 LOCAL population runner

Operational instructions for the SF-416/SF-417 correction. This document is
not execution authority or evidence of authentic runtime acceptance.

## Preconditions

Use the owner-approved, independently accepted and merged revision in a clean
LOCAL checkout. Use the repository's qualified Python environment and existing
owner-private configuration and loopback PostgreSQL connection. The existing
revision-bound bulk grant must match the exact checkout revision; obtain owner
authority for a corrected revision rather than reusing the old grant.

Keep source references, credentials, logs and original evidence LOCAL.
The runner reads the existing private source-reference register and adoption
control, and requires the existing SF367_DATABASE_URL environment variable.
Do not copy private values into GitHub or hosted conversations.

## Invocation

From the repository root, with the qualified environment active:

- `python -m scripts.sf367_population prepare` — validate existing evidence
  and register permitted IS projections; no database publication.
- `python -m scripts.sf367_population publish` — publish registered projections
  under the current authority and revocation checks.
- `python -m scripts.sf367_population reconcile` — reconcile existing
  publication state without inserting new chart data.

These are separate operations, not an automatic sequence. Verify each outcome
before proceeding. No new historical execution, replay, qualification, permit
reuse, OOS economic inspection, PAPER/live operation or external release.

## Monitoring and recovery

The runner emits synchronous stage, completed-work progress, authority-check
counts and heartbeat records, with private durable logs and a terminal summary.
Counters describe individual stages, not an overall percentage or ETA.
A long individual operation can delay the next heartbeat. No background thread
or timer is introduced.

A nonzero exit or missing terminal summary requires LOCAL inspection. Do not
automatically retry. A `KeyboardInterrupt` outside an uncertain commit phase
exits with status `INTERRUPTED` (code 2); an interrupt during an uncertain
publication commit phase is translated by the core recovery boundary into
`PopulationRecoveryRequired` and reported as `STOPPED` (code 1). In either
case, inspect the registered state and use the reconciliation operation only
when authorised. Reconciliation does not reopen original evidence or insert
new charts.

`prepare` returns `ALREADY_REGISTERED` only after validating canonical
provenance and exact population pins through the core preparation path without
rereading original payloads; an already-registered prepare result is still not
proof of publication or scientific acceptance. A successful runner exit is not
the SF-367 authentic acceptance gate: verify inventory completeness, justified
unavailable cases, chart fidelity, and connected frontend usability separately.
