# ADR-012 — Local PostgreSQL research persistence

Status: owner-approved architecture; B1 foundation merged and accepted in
[PR363](https://github.com/harishkamathuk/signalforge/pull/363).
B2 importer independently accepted for the reviewed implementation in
[PR370](https://github.com/harishkamathuk/signalforge/pull/370#pullrequestreview-6315541608),
subject to normal engineering finalisation and SF-369 local readiness before
actual migration.

Owner direction: [SF-335 decision](https://github.com/harishkamathuk/signalforge/issues/335#issuecomment-7652274684).
PR361 remains the accepted single-decision viewer. PR362's JSON inventory
publication candidate is superseded in direction, not merged.

## Decision

Reuse PostgreSQL, SQLAlchemy and Alembic. No SQLite, second migration framework
or operational database replacement. Research records are logically separate
from operational state; modeled outcomes are never operational fills. Initial
research-prefixed tables share the established migration chain. Deployment
role/database isolation must be verified before authentic import; no claim of
least-privilege provisioning is made in this increment.

Original immutable scientific evidence and accepted qualification remain
authoritative. The database is a rebuildable local projection, not new
scientific evidence. Routine reads do not re-open original evidence.
Import once transactionally; no partial publication, silent conflict overwrite
or ordinary reactivation of invalid qualification.

## B1 scope

Four tables, one frozen IS window and four registered BTC path/profile lanes:
qualification, study, decision, outcome. Only canonical decision end and
categorical outcome are projected. No prices, R, candles, terminal times,
private original opportunity identifiers or raw mixed-window records are stored.
The study/qualification IDs in B1 are fictional test pins, not proof of
authentic admission. Do not use the fictional import function on authentic
evidence. B2 must bind authenticated source/run/strategy/config/qualification
identities, local deployment and import history; no automatic admission path.

The source projection reuses exact four-lane causal reconciliation. Count one
common decision per completed-candle identity; blocked is not a loss.
Terminal at or after split is censored before consulting terminal reason.
An actionable decision at the exact split belongs to the last completed IS
candle under the existing scientific convention; it is never a chart
candidate. No terminal execution at the split is contained IS. Candidate
counts exclude censored/unsupported rows and are not proof of chart eligibility.

The repository validates all four outcomes per decision, immutable projection
digest, exact duplicate equality and qualification status. Foreign keys, primary
keys, category/grid checks and filter index enforce the persisted subset.
The caller owns the transaction; savepoint rollback protects failed imports.
Shared qualification invalidation denies all dependent studies. Trusted local
database administrators remain within the T2 model; a digest is not an
independent signature. In B1 inventory retrieval validates the full small
categorical projection before aggregating in Python. It is not yet the indexed
pagination/SQL aggregation API. No query latency claim is made.

Downgrade denies when research qualification data exists. No automatic
deletion or downgrade of an authentic database. Existing operational tables
and migration semantics remain unchanged.

## B2 implementation boundary

Migration 0012 adds explicit authentic/fictional classification and canonical
provenance. Authentic admission reuses bounded original evidence verification;
ordinary reads use PostgreSQL plus the bound private qualification authority,
not original custody. Both validity controls must permit access. No automatic
rebinding or reactivation. File-first invalidation and uncertain-commit
reconciliation follow the [inventory recovery contract](../../engineering/sf365-inventory-recovery.md).
Coordinated stale restoration is not automatically detectable; monotonic
invalidation history and recovery proof remain SF-369 requirements.

## Deferred gates

B2 authentic adoption requires private database/role/storage verification
and owner-local import/reconciliation evidence. Reviewed bounded admission,
provenance, qualification linkage and fictional failure handling are implemented. B3 API and later candles
and financial values require explicit supported field contract. Preserve exact
Decimal using PostgreSQL NUMERIC with verified fidelity when financial fields
are introduced. No economics stored in B1. Backup/recovery, concurrency,
least-privilege and authentic owner proof remain required before successor
production readiness. No new protected study, strategy change, G6 reuse,
OOS release or trading authority. G6 consumed, OOS sealed,
T09b UNPROVEN_NOT_PASS, UNKNOWN != PASS, execution_valid=false.
