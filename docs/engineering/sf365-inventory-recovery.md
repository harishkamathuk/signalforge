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

## Recovery and restore (#369)

Before backup, stop publications/readers, reconcile all invalidations, and
capture the database and status records as a coordinated owner-private set.
Never restore older VALID status over current status in place, even if the
directory inode stays unchanged. A whole-directory restore normally changes
the identity and is denied; a stale copy at another path is denied. No
automatic recovery of such a replacement or rebinding is authorised. If
status history cannot be established, keep access denied and escalate to the
owner and 04 as applicable. A coordinated stale rollback of both stores is
outside automatic detection: the trusted owner must enforce monotonic status
history and retain invalidation records outside any rollback set. SF-369 must
prove the actual backup, restore, permissions and role procedures before
authentic adoption, except for the bounded initial-adoption decision below.

### Bounded initial adoption exception

The [owner decision of 12 December 2026](https://github.com/harishkamathuk/signalforge/issues/369#issuecomment-7661552151)
permits initial authentic SF-365 owner-local IS inventory publication and
committed inventory reconciliation using the accepted implementation at
`32a18157a8b258ce33ca59120c1a208653907b56`, subject to applicable independent
acceptance and establishment of the controls below. The completed PostgreSQL
deployment, restricted roles, isolation, migration validation, transactional
publication and fictional database recovery evidence are accepted for this
bounded initial adoption.

Full coordinated filesystem/PostgreSQL restoration and interrupted invalidation
recovery demonstrations are deferred under SF-369, not deemed passed.
Before initial authentic publication, the owner must:

- Preserve the existing canonical qualification authority.
- Establish owner-private monotonic invalidation history outside any rollback
  set.
- Establish the coordinated backup procedure above, with publications/readers
  stopped and all outstanding invalidations reconciled before each backup.
- Prohibit restoration of superseded VALID status and automatic authority
  rebinding.
- Keep access denied whenever qualification or recovery integrity is uncertain.
- Keep database credentials outside the frontend and prohibit external
  transmission of private evidence.

This exception does not authorise restoration of authentic inventory until
coordinated recovery procedures are qualified. Existing file-first invalidation
and retry obligations remain binding; deferral of their local demonstration
does not defer their use. Ordinary restart with the same valid bound authority
and committed database requires no original admission.

SF-369 remains open until deferred recovery requirements are demonstrated or
formally revised. SF-365 remains open until authentic import and reconciliation
are accepted. No additional historical execution, scientific requalification
or change to accepted scientific semantics is authorised.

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
