# SF-335 authentic local adapter — proposed V1 contract

Status: code-only implementation proposal. Not an owner grant, scientific
approval or original-source authentication. #335 remains open after the first
authentic demonstration.

## Standing-local successor

The historical grant/lease/fingerprint/nonrestartability path below remains
unchanged for its archived grants; never reuse consumed slots. Ordinary local
inspection now follows [standing-local inspection V1](sf335-standing-local-inspection-v1.md)
under owner decision #357 / 7636000049. It creates a private IS-only artifact
once and restarts the artifact-only viewer without per-session research grants.
This explicit successor does not alter historical producer/verifier permits.

## Scientific scope and trust

Reuse preserved four-lane original saved evidence, not a new backtest. Admit
only one preselected IS decision and wholly IS source candle chunks. Existing
structural verification traverses mixed saved containers and checks
all-window lifecycle, R and action structures. That internal traversal
requires explicit 00 approval; no human OOS inspection, derived OOS metrics or
output. Strict UNKNOWN is not PASS; T09b remains unproven; execution_valid=false.
Modeled fills and gross R are not observed fills or net/monetary profitability.
G6 remains consumed.

The reader uses the accepted original custody anchors and existing receipt,
ACK, attestation and saved verifier contracts without invoking historical
producer, replay, acquisition or the consumed G6 release. Descriptor-based
reads are restricted to exact pinned files, approved set membership and
active-marker absence checks. Earlier IS blockers retain causal lifecycle,
not unrelated economics. No original mutation or directory discovery.
T2 trusts the owner UID, operating system, locally installed software and
browser. This is not hostile same-UID isolation or OS attestation.

## Approval-time commitment (F01, F04)

00 and 04 must accept the exact implementation and independently retained
private audit-to-chunk linkage, fields/units, T2 assumptions, resources and
restart policy. A schema-valid local configuration alone is not permission.

The owner creates the exact scope in an owner-only 0700 control directory,
with 0600 single-link config/scope files. Software, custody, candle and control
roots must be disjoint. Scope includes exact file/component pins, original
source and producer/verifier anchors, selected IS decision, context, per-lane
disclosure, explicit resource limits, runtime fingerprint, random public
approval slot and a **secret independent 256-bit random commitment_nonce**
(generated locally with secrets.token_hex(32)). The nonce never leaves WSL.
The scope includes config_sha256 over the exact config bytes. Source pins are
bound to the independently retained audit-to-chunk qualification record by
qualification_record_sha256. The adapter does not establish that record's
scientific adequacy from a digest or a self-consistent sidecar; actual private
qualification remains a separate authorised LOCAL gate.

After preparing the approved software fingerprint and exact scope bytes, the
local control-only --commit-scope command produces the domain-separated
SHA-256 commitment to the exact bytes including the secret nonce. This is the
only scope commitment published; no private file digests, nonce or data are
published. The GitHub comment URL is supplied separately at launch so no
self-referential hash is required.

After reviewed merge and independent 04 acceptance, the owner makes a new
unmodified comment on #335 containing exactly these fields (one per line):

    decision: APPROVE_SF335_IS_SINGLE_DECISION_READ_ONLY_V1
    software_revision: <reviewed merge SHA>
    implementation_pr: <PR number>
    approval_slot: <random public slot>
    scope_commitment: <nonce-protected exact scope commitment>
    scope: ONE_PRIVATE_IS_DECISION
    allow_mixed_saved_authentication: true
    allow_full_saved_structure_checks: true
    candle_binding: OWNER_RETAINED_ACCEPTED_ORIGINAL_AUDIT
    display: OWNER_PRIVATE_LOOPBACK_ONLY
    private_scope: OWNER_RETAINED_EXACT_FILES_FIELDS_LIMITS

The launcher verifies comment owner, exact fields, creation after merge,
unchanged creation/update timestamp, exact merge revision, immutable scope
commitment, config pin, private UID, expiry and revocation through the
existing local authenticated gh session. Editing the scope or comment,
including repinning a self-consistent alternate candle pair, requires a new
owner decision. No automatic retry, scope fallback, or automatic renewal of
admission. A separate control marker and nonblocking session lock enforce
single-use or expressly approved manual restart semantics.

## Executed build identity (F02)

Use an isolated dedicated Python virtual environment, run Python with -I -B,
install locked frontend dependencies and build from the reviewed clean
checkout. --prepare-runtime requires .output absent (move any obsolete
software build aside manually; no automatic deletion), builds and fingerprints
the actual production output, tracked application/research code directories,
canonical Python and Node binaries, Python standard library and installed
library trees. No original roots are inspected. Safe internal library links
are pinned, external/aliased output entry points denied. The fingerprint is
local, revision-bound byte identity, not reproducible-build proof or hostile
host attestation. The trusted owner must attest the clean build/dependency
installation process; original runtime suitability is still unproved.

The exact runtime_sha256 is committed in the owner scope. Before original IO,
the launcher verifies actual software, stages the byte-identical built output
in a private software-only temporary directory under control_root, and denies
ancestor node_modules fallback. The canonical Node binary launches the staged
entry with --no-global-search-paths and no NODE_PATH or user-supplied Node
options. Verify the staged output and runtime again immediately before launch.
No unpinned ignored .output may be used. The temporary software copy is
removed on ordinary shutdown.

## Finite admission and service lifetime (F03, F06)

The code implements conservative proposed maximums, subject to 00/04
agreement and local resource qualification: one-hour grant, 120-second remote
lease, 120-second startup and CPU ceilings, 4 GiB address-space ceiling,
512 MiB per original file, 2 GiB total original reads, 42–44 pinned original
files, two wholly IS candle chunks and 120 contiguous context minutes.
The actual approved scope may be smaller. These are not owner-approved
resource allocations or evidence that original files will fit.

Admission is nonrenewable: the minimum of grant expiry, remote lease and
startup deadline, using UTC and monotonic clocks. Check private controls
before and after each original read/marker/membership operation, including
bounded read blocks. Denial latches; CPU/address-space and wall alarm bound
admission in the launcher. No subsequent original reads after a detected
denial. No claim of atomic revocation inside an already in-flight OS syscall.
Original bytes are not retained after selection; the bounded view is held
only in service memory. No request can select another file, ID or interval.

Serving checks private controls on every request; remote approval revalidated
within its finite lease. Scope expiry clears service memory by timer; denial
clears it permanently. No original reread/retry to refresh the view. A short
response TTL (maximum 15 seconds, also bounded by remaining grant/lease) is
reduced by proxy and browser request elapsed time. The client polls every
10 seconds and independently expires the mounted view even without a
successful poll, clears on hide/pagehide and revalidates on focus/pageshow.
Late successes do not revive an expired request. Remote comment revocation
can be observed only at lease renewal; local revocation is checked on
subsequent serve. Already delivered pixels, paused/suspended browser JS,
screenshots and devtools captures cannot be retroactively revoked. Do not
claim a stronger guarantee than active-browser best-effort clearing under T2.

## Presentation (F05)

The separate signalforge-explorer-authentic-is-v1 presentation contains only
one approved decision, source OHLC and four lanes. Support contained CLOSED
STOP/TARGET, unfilled EXPIRED and causally proven BLOCKED. An IS decision at
the exact split is scientifically IS but outside this first chart subset.
Cross-window/unresolved lanes or unapproved required chronology deny the
whole view. The frozen BTC arm_intent sets validity exactly five minutes after the
completed decision. Entry may start at that decision boundary but must
precede validity and any saved cutoff; a filled position may close later.
Pre-entry invalidation must precede both boundaries. VALIDITY_WINDOW_END
must be exactly at the validity boundary, after the final minute Close;
a strictly earlier cutoff precludes that reason, while an equal cutoff
does not displace completed-candle expiry. The frozen BTC strategy has no
daily entry cutoff. The optional saved cutoff is checked conservatively
for chronology; STRATEGY_CUTOFF remains outside this V1 supported subset
and is denied, not recategorised. Required validity and any cutoff boundary
must be separately allowed and contained in context.
No substitution or inferred trace.

An expired setup can have a saved modeled stop; it is preserved when approved.
No-fill entry/exit/R and absent post-fill target are not applicable, but
unapproved fields are withheld, not mislabeled nonexistent. Unsupported or
not-persisted values are unavailable. Raw trigger, independent signal stop,
indicators and exact trace are unavailable; no recomputation. Exact saved
decimal values in details, approximate chart axes. Unknown volume is null
and histogram omitted. No original IDs or out-of-context timestamps.

## Verification and remaining scope (F07)

CI is synthetic only. Generated four-lane science is persisted, independently
verified, admitted via actual pinned custody and candle readers (only
synthetic source/window/anchor trust edges substituted in the test process),
projected by the actual service and passed through the built Node API to the
Atlas. Chromium tests exercise chart canvas and profile/path controls and
denial. Focused tests cover scope repinning, file alias/hardlink denial,
restart/concurrent session, read deadline, expiry, saved stop chronology and
valid synthetic OOS noninterference. Refer to the exact-head CI results;
the existence of a test is not a claim that it passed.

Independent 04 must review exact code, trust substitutions and result.
The owner must verify actual WSL artifact/runtime suitability, private audit
binding, chart, listeners, denial/expiry, source/value reconciliation and
absence of original writes within separately approved scope. Report only
authorised coarse status; no private payload, HAR, screenshots or logs leave
WSL. Browsing, aggregate summary, exports and expansion beyond one decision
remain outside this milestone.

## Operational diagnostics and readiness

Fixed stage and coarse operational failure categories are owner-local console
status, not a scientific verdict or a public release of evidence. A bounded
per-startup JSONL journal in the existing private control root retains stage
wall/Python-process CPU, process peak RSS, debited read budget and safe child
exit status. Records exclude all exception strings, payloads, private paths,
identifiers and raw subprocess output. Numerical metrics are source-dependent;
keep the journal private under the same owner-UID T2 model. fsync at stage
boundaries preserves completed observations where the OS permits. Abrupt
termination may leave only the last START; no cause can be inferred from that.

Launcher-only readiness uses the private transport token and a fresh random
instance challenge at `/api/atlas/ready`, which checks `/v1/ready` on the Python
backend. Neither endpoint selects or returns evidence, renews authority or
bypasses serving admission. The launcher additionally probes the actual HTML
route and checks child liveness before announcing the URL. The readiness
allowance is bounded by the existing nonrenewable admission deadline; no
resource ceilings, session consumption, scientific checks or restart policy
are changed. Ordinary SIGTERM/interrupt cleans up the owned process group,
backend and stage copy; SIGKILL cannot guarantee cleanup.
