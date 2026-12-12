# SF-335 standing LOCAL IS inspection V1

Governing decision: [APPROVE_STANDING_LOCAL_IS_RESEARCH_AND_DEVELOPMENT_AUTHORITY_V1](https://github.com/harishkamathuk/signalforge/issues/357#issuecomment-7636000049).
Implementation authority: owner IMP brief, LOCAL WSL. This is the explicit
successor for ordinary inspection, not a bypass of the legacy grant launcher.
Original 04 M01–M04 were retrieved from the linked 04 handoff and reconciled
below. Targeted review and actual acceptance results belong in the PR.

## Four boundaries

1. Immutable original research and protected producer/verifier permits retain
   their historical contracts. No rerun, replay, selection, permit reuse or G6
   repeat follows from this contract.
2. Reuse accepted scientific qualification. The retained preparation record must
   match its independently retained pin, saved sets, source binding, selected
   decision, candle chunks/context, disclosure, four-lane/source/candle checks
   and existing accepted original anchors. Existing private audit linkage is
   reused at owner-local T2 assurance, not re-created from a digest. Original
   [scientific acceptance](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7497171995)
   stays distinct from standing private inspection permission.
3. Bounded creation reads the exact original allowlist once, verifies existing
   receipts/ACKs/attestations and saved structures, then projects the unchanged
   selected IS case. This is projection input revalidation, not another
   historical preparation, execution or candidate search. No new methodology.
4. Restartable viewer reads only the resulting registered IS artifact. It has
   no original configuration, reader, authority or research execution import.
   No original read or protected attempt is necessary for startup or restart.

Legacy scopes are parsed only as retained scientific selection/pin records.
Their session nonce, deadline, runtime hash and consumed slot confer no standing
permission and are not changed, revived or used as dummy authority. New
`InspectionSelection` explicitly omits those fields. Legacy launcher/session
semantics remain unchanged. An active legacy application is not terminated.

## Qualification identity and invalidation — M01

The private publication receipt binds the retained qualification digest,
selection digest, complete exact per-lane component/custody pins, accepted
source/audit/matrix, producer/verifier revisions, original dataset/windows,
strategy/version/config/calculation identities and saved scientific
classifications. Historical attempt/permit identities remain in the pinned
custody records. Creator revision records projection software, not original
study revision. Assurance remains trusted-owner T2, not hostile-host proof.

- Source/evidence changes invalidate affected qualification. Record INVALID in
  the shared qualification status; every artifact depending on that record
  then denies. Do not repair originals or silently repin an altered result.
- Changed strategy/scientific methodology needs qualification for the changed
  study. A verifier defect requires a focused impact assessment.
- Projection/schema changes require projection revalidation and new immutable
  publication; no automatic original study requalification. Chart styling,
  unrelated docs and benign dependencies do not invalidate historical science.
- Local viewing revocation and supersession are separate mutable status fields;
  they preserve immutable acceptance and historical qualification.
- Revalidating an INVALID qualification requires new accepted evidence; an
  ordinary ACTIVE status update cannot silently resurrect it.

The runtime cannot discover changes to originals without reading originals.
The trusted owner/maintenance process must invalidate affected qualification
when a dependency change or defect is established. This is an explicit T2
responsibility, not a promise of per-view source monitoring.

## Artifact and publication — M02

A private store has owner-only 0700 directories:

```text
STORE/
  objects/RANDOM_OBJECT/view.json
  objects/RANDOM_OBJECT/receipt.json
  registrations/EXPLICIT_CASE.json
  status/EXPLICIT_CASE.json
  qualifications/PRIVATE_QUALIFICATION_DIGEST.json
  logs/session-RANDOM/...
```

A fixed `store.json` marker prevents the viewer treating an arbitrary private
original directory as an artifact store before logging. All files are 0600,
single-link and canonical when read. Original-dependent
IDs, hashes, source/run/config provenance and qualification metadata stay in
the private receipt/registration. The browser receives only the closed
`signalforge-explorer-authentic-is-v1` payload. Its constant view ID and exact
permitted bytes depend only on admitted IS content, not OOS continuation or
receipt identity. No original paths, raw text, manifests or receipts are served.

Publication durably writes a fresh object payload+receipt, qualification state
and case status before exclusively committing a fully written registration.
Registration pins the receipt and payload independently. No accepted case is
overwritten. Partial/unregistered objects and interrupted status records are
not viewable and remain retained for investigation. Recovery uses a new
explicit publication reference to the same selected case after appropriate
projection validation; never a fallback to another decision. No directory
browsing endpoint, uploads, exports, database or automatic deletion.

Hashes are integrity pins, not signatures. An owner who rewrites every local
trust record is outside the accepted T2 threat model; no signing platform is
introduced. Wrong/forged receipt against existing registration is rejected.

First delivery retains the supported CLOSED STOP/TARGET, unfilled EXPIRED and
causally verified BLOCKED subset, four lanes and existing field/context limits.
Unsupported OPEN/ARMED/cross-boundary/exact-split cases are denied as a whole;
no eventual OOS reason, exit, duration or R is projected. This is fail-closed
containment, not a claim of general cutoff-censor rendering. Indicator/raw
trigger/independent stop/trace remain unavailable. Missing/withheld/not-applicable
stay distinct. Modeled fills are not observed execution; candles remain source
observations. Strict UNKNOWN != PASS; T09b UNPROVEN_NOT_PASS; execution_valid=false;
G6 consumed; OOS SEALED. No additional economic fields are approved here.

## Ordinary viewing, recovery and resources — M03/M04

No per-view remote owner lookup, approval comment/nonce, runtime/dependency
closure hashing, original reauthentication, scope consumption or scientific
requalification. Installation follows conventional trusted-owner Python/Node
practice. Run isolated Python (`-I -B`); require Node on PATH and a built app.
The old Pluggy-wide and copied-static-asset mode denials do not apply to the
new artifact viewer because it does not fingerprint the whole software tree.
Do not change system links or recursively chmod installations. Artifact/control
privacy checks remain. Legacy guards are not relaxed.

Viewer startup has a 30-second operational deadline, including a 20-second
readiness allowance. It checks the actual new child instance, Python backend
and HTML route, reusing PR359 readiness. Requests read at most 256 KiB payload,
256 KiB receipt and small control records; four concurrent requests and existing
socket deadlines remain. No server lifetime research ceiling. Local status is
checked every response, with 15-second browser lease and existing polling/hide/
focus clearing; denial latches until an ordinary new viewer process. Revocation
cannot erase already delivered pixels, screenshots or paused browser memory.

Creation defaults: 600s wall/CPU, 4 GiB address space; maxima configurable in the
private selection model up to 3600s/8 GiB. Defaults provide headroom over the
retained approximately 108s original qualification workload; they are projection
operational limits, not measured creation duration or modified protected-study
policy. Original file/read/view/context ceilings remain 512 MiB/2 GiB/44 files,
256 KiB view and 120 minutes. Actual creation is measured privately. A store
`projection.revoked` marker stops creation checks; `view.revoked` stops all
future artifact responses. No automatic original retry.

Benign restart and restoring a byte-identical verified backup are ordinary.
Different artifact bytes need projection revalidation/new registration. Existing
registrations never silently select another case. Explicit status can revoke,
supersede or invalidate without deleting evidence or acceptance.

## Preserve logs locally

After safe input/store preflight, every command creates a new persistent
`logs/session-RANDOM` directory. Unsafe/unreadable paths are denied before
writing and may yield only fixed console status. It
retains `operations.jsonl`, `sf335-diagnostic-RANDOM.jsonl` and `retention.txt`.
No automatic rotation/deletion, including failures and ordinary teardown.
Keep the store outside temporary cleanup/repository/public sharing. Backups and
retention are owner-private; do not attach logs or store files to GitHub/Cloud.

The journal retains stage timing, Python-process CPU (child CPU excluded), peak
RSS and debited original-read counts. Operations retain redacted Node stdout,
Node stderr, software exception tracebacks, component paths and fixed backend
route/status, plus startup/termination events. Known transport secrets and
credential patterns are redacted; environment/locals are never dumped. Logs
contain no browser evidence responses. Creator errors crossing mixed-window
processing retain traceback frame locations/chains only: never exception
messages, source lines, locals, mixed payloads or OOS economic values. This
restriction remains despite broader private IS debugging authority.

All available permitted diagnostics are preserved, not arbitrary sensitive
bytes. A 32 MiB session log budget and 64 KiB child-line bound prevent runaway
output; overflow/storage failure latches denial and stops the application
rather than silently continuing with missing logs. SIGKILL/OOM/power loss/full
disk can prevent final records; a last START proves only last stage reached.

## Local command sequence

After reviewed implementation, reuse retained files locally (never paste their
contents or paths into hosted chat). Node and Python dependencies already
installed may be reused. Build in the software checkout:

```sh
cd apps/backtest-explorer
npm run build
cd ../..
```

Create once, preserving existing records and the same selected case:

```sh
python -I -B scripts/sf335_inspection.py create --store "$SF335_ARTIFACT_STORE" \
  --case existing-case --retained-config "$SF335_LOCAL_CONFIG" \
  --qualification "$SF335_RETAINED_QUALIFICATION"
```

Normal startup and every subsequent restart use the identical command:

```sh
python -I -B scripts/sf335_inspection.py view --store "$SF335_ARTIFACT_STORE" --case existing-case
```

Stop with Ctrl+C. Local diagnostics remain. No original-data flags are accepted
in view mode. Use only the printed loopback `/authentic` URL. Owner privately
checks real candles/four lanes; software readiness or synthetic CI alone is not
authentic chart acceptance. Hosted agents receive only coarse status/reconciliation
results from local routines, never original values, browser payloads, screenshots,
private paths, IDs or detailed diagnostics.

For explicit local revocation (no original IO):

```sh
python -I -B scripts/sf335_inspection.py status --store "$SF335_ARTIFACT_STORE" \
  --case existing-case --permission REVOKED --qualification VALID
```

Use `--qualification INVALID` for an established qualification defect, or
`--superseded-by EXPLICIT_REFERENCE` for supersession. Invalidity applies to all
artifacts sharing the qualification. No permission change undoes scientific
invalidity. No linked issue closes or merge occurs automatically.
