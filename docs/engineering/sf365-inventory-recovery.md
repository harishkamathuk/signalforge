# SF-365 — Local inventory publication and recovery

Contract for SF-365, independently accepted for the reviewed implementation
in [PR370](https://github.com/harishkamathuk/signalforge/pull/370#pullrequestreview-6315541608).
Actual adoption remains subject to SF-369 readiness. No change to accepted
scientific admission, original evidence or chart viewer.

## Qualification authority

An authentic study binds the canonical private ArtifactStore directory instance
(absolute path, device and inode) and immutable case registration via a digest.
A copied directory, different case or replacement directory is not an alternate
authority. The digest is local private metadata, not a portable study identity.
Both PostgreSQL qualification validity and the bound existing filesystem
qualification/registration must permit access. Missing, invalid, revoked,
superseded or mismatching status denies. Neither store can overrule denial in
the other. No normal reactivation or rebinding operation exists.

For a published inventory, use the local importer command with --invalidate
and the original --store/--case and --confirm-local-readiness, without original
inputs. This writes durable filesystem INVALID first, then latches database
INVALID. Retry after interruption using the same canonical authority. Legacy
file-only invalidation still denies the inventory but must be reconciled to
the database before backup or restore. Database-only invalidation denies the
inventory; do not rely on it alone for the existing chart viewer.

## Recovery and rebuild (#369)

The database is a rebuildable projection of the original qualified scientific
evidence, not authoritative trading state. The
[owner rebuild-first decision](https://github.com/harishkamathuk/signalforge/issues/369#issuecomment-7661792836)
supersedes the coordinated recovery prerequisite for initial adoption in
[PR371](https://github.com/harishkamathuk/signalforge/pull/371).

The completed local PostgreSQL deployment, role isolation, migration,
transactional publication and fictional database recovery evidence are accepted
for initial SF-365 publication using implementation
`32a18157a8b258ce33ca59120c1a208653907b56`. No further installation tests or
coordinated backup infrastructure are prerequisites. Before publication, the
trusted owner must retain the original evidence and existing canonical
qualification authority, preserve monotonic invalidation history privately
outside any rollback set, and keep credentials out of the frontend and private
evidence out of external systems. Ordinary owner-managed records suffice;
no new automated ledger is required.

Ordinary restart with the same valid bound authority and committed database
requires no original admission. Reconcile uncertain commits before retrying.
If the projection is lost or unusable, keep access denied and rebuild only the
dedicated research database, using the accepted migration chain and restricted
roles. Reimport the same currently qualified saved evidence with the existing
bounded importer and original canonical store/case, then reconcile committed
inventory. This is re-admission of saved evidence, not historical execution.
Do not rebuild or reimport to circumvent an invalidation, ambiguous commit,
or a known database-only denial. If qualification history or the original
canonical authority is missing, invalid, superseded or uncertain, deny access
and escalate to the owner and 04 as applicable. No automatic reactivation,
replacement-directory admission or authority rebinding is authorised.

Coordinated backup is optional for the rebuild-first projection. If taken,
stop publications/readers, reconcile all invalidations, and capture the
database and status records as an owner-private set. Never restore superseded
VALID status. Coordinated stale rollback of both stores is not automatically
detectable. Restoration of authentic inventory remains prohibited until
coordinated recovery is qualified. Existing file-first invalidation and retry
obligations remain binding. The local demonstration of interrupted
invalidation recovery remains deferred, not passed.

SF-369 remains open for practical rebuild evidence and remaining operational
requirements; full coordinated restoration is not a prerequisite for the
initial import or the rebuild-first path. SF-365 remains open until authentic
import and committed reconciliation are accepted. No new historical execution,
scientific requalification or change to scientific semantics is authorised.

## Operator outcomes

Import uses --retained-config and --qualification with --store, --case and
--confirm-local-readiness. SF365_DATABASE_URL is a private local PostgreSQL
connection string. Never publish it. Exit 0 SF365_PUBLISHED or
SF365_ALREADY_PUBLISHED means fresh committed readback verified. Exit 1
SF365_UNAVAILABLE means no successful commit was reported by this invocation;
it does not prove that no previous study exists. Exit 2
SF365_COMMIT_UNCERTAIN or SF365_COMMITTED_UNVERIFIED means do not blindly
rerun the original import. Use --reconcile with the same --store, --case,
--confirm-local-readiness and local database connection, no original inputs.
It verifies the unique authentic study and projection digest, classification,
bound authority and both validity controls via a fresh database connection.
SF365_RECONCILED means verified existing publication, not new execution.
An absent/ambiguous/invalid record denies reconciliation; investigate locally
rather than infer rollback. If invalidation is interrupted, repeat --invalidate.
No public economic values, original payloads or credentials in diagnostics.

Scientific restrictions remain unchanged: G6 consumed, OOS sealed,
UNKNOWN != PASS, T09b UNPROVEN_NOT_PASS, execution_valid=false.
