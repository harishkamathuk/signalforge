# SF-308 — Bounded private IS-only disclosure adapter

**Status:** conditional v2 COR candidate only; private release remains prohibited.


## Independent 04 M01/M02 COR — controlling v3 release contract (8 December 2026)

Review authority: https://github.com/harishkamathuk/signalforge/pull/333#pullrequestreview-6235687061 . The accepted original G1–G5 saved evidence is reusable under the T2 trusted-owner model; this is NOT actual G6 release approval. M01/M02 change authority and privacy-facing contract ONLY. Earlier v1/v2 authority and report descriptions below remain historical and are superseded where conflicting.

**M01 — require independently authenticated fresh decision.** The fixed new owner-private 0600 authority file is `~/.config/signalforge/sf308-v3-is-disclosure-authority.json` with `sf308-is-owner-disclosure-authority-v3` schema. It includes `fresh_release_decision` and `fresh_release_body_sha256` independently checked against the real HTTPS GitHub issue-comment endpoint at release time; the comment author must be `harishkamathuk`. The *future* issue #308 comment body must contain exactly one each of these plain lines (with actual, verified values, not placeholders):

```text
decision: APPROVE_SF308_PRIVATE_IS_RELEASE_V3
disclosure_revision: <exact merged PR333 revision>
study_id: SF308_HISTORICAL_IS_GROSS_R_V1
attempt_id: sf308-protected-v2-365d-20261207-a1
scope: RELEASE_FOUR_SCENARIO_IS_GROSS_ONLY
admission_contract: sf308-v2-saved-evidence-admission-v1
```

The runtime also retrieves GitHub PR #333 metadata, requiring merged=true, base=develop and exact merge_commit_sha equal the clean checkout revision. Missing GitHub connectivity, malformed/nonexistent owner comment, old STOP/review decision, inconsistent body digest, scope/study/revision or unmerged PR **fail closed** before original custody access. It does **not** generate or request the reserved future owner decision. The current correction is not that authority; no real v3 authority exists or should be created before independent 04 closure, FIN and explicit 00 G6 release approval.

**M02 — explicit, confidentiality-safe report.** Versioned private report schema `sf308-private-owner-is-gross-r-v3`, receipt schema `sf308-private-is-release-receipt-v3`. The report carries four per-lane IS-only coarse independently validated strict reference status values (ELIGIBILITY_INDETERMINATE, ELIGIBLE_UNASSESSED, ASSESSED_ZERO_ELIGIBLE or COMPLETE), marked `execution_eligibility_proven=false` regardless of value. Neither strict source masks, numeric coverage details nor OOS status/rows are emitted. Original immutable saved schema `scenario-result-v2`, original saved report contract `sf283-contained-gross-r-v1`, original historical admission `SF308_HISTORICAL_V1`, and separately versioned *new* `sf308-v2-saved-evidence-admission-v1` are kept distinct in provenance. Receipt and post-commit read-only recovery require the same new admission, revision and future owner decision identities, not only file hashes.

**Evidence:** Only synthetic/fictitious test data, actual source-derived strict early-stop and canonical four-lane replay; no original protected source read, historical rerun or private release. Original scientific math, A+B=D, A=Q+X, R/Q, thresholds, selection, causal masks and immutability remain unchanged. Pre-FIN: PR333 DRAFT, IS WITHHELD, OOS SEALED, strict UNKNOWN != PASS, `execution_valid=false`, T09b UNPROVEN_NOT_PASS, #308 OPEN.

## Binding v2 COR amendment — supersedes conflicting v1 operating text below

Owner [#7499677953](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7499677953) authorises **engineering COR only**. Actual IS release remains STOP/WITHHELD until a fresh 00 post-FIN private-release decision. Never reuse or renew the failed v1 authority; never retry the original release.

- Admission identity: `sf308-v2-saved-evidence-admission-v1`. Original immutable scenario result (`scenario-result-v2` schema, `sf283-contained-gross-r-v1` report identity, `SF308_HISTORICAL_V1` admission) is **not edited or retroactively relabelled**.
- The legacy `verify_v2_structure(FULL/IS)` retains strict completeness. Separately named `verify_scenario_v2_saved_structure` validates saved canonical structure, complete IS source, and independent strict E/I/? consistency **without requiring strict eligibility completeness**. Use only AFTER authentic original Stage 6 `SOURCE_REPLAY_VERIFIED` source-bound independent replay attestation, original receipts/ACKs, eight consumed scopes/grants, original four immutable identities, and full four-lane causal cohort/cutoff verification have all passed. Attestation was produced from an independent source-derived completed-5m actionable oracle and complete 1m modeled event replay. No new original source read or verifier CLI is permitted.
- The required **new** trusted owner disclosure authority is fixed at `~/.config/signalforge/sf308-v2-is-disclosure-authority.json` with schema `sf308-is-owner-disclosure-authority-v2`. It binds old decisions, this COR, the independently verified original 04 ACCEPT and an as-yet-unissued **fresh 00 private release decision**. The owner must independently authenticate that future GitHub decision; merely supplying a plausible URL is not GitHub evidence. The old v1 authority is rejected.
- The report/receipt use v2 versioned identities; prior aggregate allowlist/thresholds, authentic G1–G5, separate G6, privacy and immutable no-replace custody are unchanged. V1–V4 roots untouched; strict UNKNOWN never PASS; `execution_valid=false`, IS WITHHELD, OOS SEALED and T09b UNPROVEN_NOT_PASS remain binding until separately authorised release.

Original owner disclosure decision: https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7497074896

Binding aggregate allowlist amendment: https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7497269333

Authentic historical 04.06 ACCEPT (durably reconciled): https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7497171995

This is a standalone read-only saved-evidence adapter for the completed original
SF-308 v2 365-day study. The accepted historical producer/verifier revision is
\`2f21d2d7995bf901ef184fa23f9be142f245ab5c\`. The disclosure revision is
a **separate later exact merged Git SHA**. No original market-source load,
worker, protected verifier CLI, source replay or historical permit renewal occurs.

## Authorisation and custody

The authentic 04.06 scientific ACCEPT and evidence basis is now durably
reconciled on issue #308 as GitHub comment #7497171995. The trusted owner
must still bind that exact accepted comment and its evidence digest in the
independent private disclosure record.
The owner creates a **new and separate disclosure-only** canonical T2 authority
record **after** 04 disclosure-code ACCEPT, exact-head CI, eligible FIN, merge
and successful postmerge checks. There is no default/fallback authority.

Fixed private authority path (owned by invoking UID, regular single-linked
0600 file in 0700 directory):

\`~/.config/signalforge/sf308-is-disclosure-authority.json\`

The record schema is \`sf308-is-owner-disclosure-authority-v1\` and requires:

- Both exact owner disclosure decision URLs, the pinned 04 GitHub ACCEPT
  comment URL and SHA-256 of the accepted 04 evidence record;
- Owner UID, fixed \`owner-uid-<UID>\` recipient, IS-only release scope and
  exact original study/attempt identities;
- Frozen audited source lineage digests and approved study matrix SHA-256;
- Original execution and verifier revisions, both the accepted historical
  merge SHA, plus the **different** final disclosure merge SHA;
- For EACH of the four registered scenario names, the exact SHA-256 values
  of original worker receipt, execution parent ACK, verifier source-replay
  attestation and verifier parent ACK;
- Canonical UTC \`not_before\`/\`expires_at\`, validity <=24h, \`revoked=false\`.

Record creation and initial values are trusted owner actions, not commands the
adapter issues. Owner may revoke using the independent fixed
\`sf308-is-disclosure-authority.revoked\` marker. A copied study/verification
permit or an arbitrary CLI-provided path cannot authorise disclosure.

The original root is fixed beneath the owner's home at
\`signalforge-private/sf308-protected-v2-365d-20261207-a1\`, private
0700. No edits whatsoever are permitted within it. The 04-reviewed
authority-bound receipt/ACK/attestation evidence is read and compared to the
current original saved bytes, including the 16 component-file hashes
contained in the original worker receipts. All original single-use
permit-consumption records remain untouched. The existing original-source-free
canonical saved-byte structural and IS-only source/strict checks are reused.
Any inconsistency aborts the whole release.

The authenticated private destination has a distinct pre-existing owner 0700
**parent** directory \`~/.local/share/signalforge/\`. It must be created by
the owner before release, outside historical custody. The final directory
\`sf308-is-disclosure/\` MUST NOT already exist. The adapter writes both
0600 files to exclusive 0700 \`sf308-is-disclosure.staging/\`, fsyncs, checks
current authority again and atomically promotes the entire directory with
Linux no-replace rename. The release is valid only when BOTH \`report.json\`
and \`receipt.json\` are in the final directory. Interrupted staging remains
private and must not be retried/cleaned up automatically. Receipt includes
SHA-256 and exact byte length of the canonical report, reporter revision,
owner UID and digest of the authenticated independent disclosure record.

## Contents

One private four-scenario report for UTC IS [2025-10-31,2026-07-01).
Per lane: D, A, B, Q, X, Q/A qualified coverage (undefined when A=0),
gross modeled R total, mean R per qualified trade, and each predeclared
threshold screen. Additional owner-approved existing IS aggregate fields are
win rate, minimum/maximum/mean holding duration in 1-minute buckets,
profit factor R, maximum cumulative modeled R drawdown, closed-trade
frequency per 1,000 expected completed 5-minute decisions, modeled exit
reason counts, cutoff lifecycle counts and the two existing non-pooled
expectancy-sensitivity comparisons. Existing DEFINED/UNDEFINED semantics,
units and denominators remain unchanged; these descriptive metrics do NOT
alter the scientific screens. Four-lane classification calls existing
\`sf308_is_economic_report.classify_four\` unchanged. No pooling, OOS
economics, external upload, trade rows, observed fills, fees, funding or
claims of net/executable profitability.

Neither successful nor blocked commands emit economic figures or confidential
exception text to stdout; only fixed coarse JSON status.

## Release controls

Never invoke before the accepted actual 04 assurance comment is recorded
on GitHub and reviewed, the disclosure PR exact-head 04 ACCEPT and CI have
succeeded, FIN has merged, postmerge CI has passed, and the owner has
constructed/authenticated the independent private record and original
four-lane SHA bindings.

Run **only on the approved clean local WSL checkout** using
\`python -m scripts.sf308_is_private_disclosure\`. There are deliberately no
arguments. A run can write one private owner report only; it is not a
general reporting service.

This is internal T2 scientific research assurance, not third-party
host attestation. T09b remains UNPROVEN_NOT_PASS; ADR-011 UNKNOWN != PASS;
execution_valid=false; original v1–v4 evidence immutable; OOS SEALED;
#308 OPEN until owner reconciliation. No Gate E, PAPER or live authority.


## Accepted 04 evidence binding — required trusted-owner procedure

The immutable GitHub scientific ACCEPT is issue #308 comment #7497171995,
and the SHA-256 of its **exact UTF-8 API comment body** is hard-pinned
in the adapter as
\`c872e72d5fa3829ca4c150e152c83a8030434a533c19c4ed28ce11163d540390\`.
The frozen independent A04 matrix SHA is similarly pinned as
\`e9071d96756e2274423550424471b5ac1f6b70d6b83b197ac43675be8515a0a5\`.
Neither value can come from a self-supplied owner authority record.

Before the disclosure-only authority is created, the trusted owner must
retrieve the authentic comment body directly using an authenticated GitHub
client, calculate SHA-256 over those exact UTF-8 bytes locally and compare
with the pinned code constant. Check the commenter/review identity,
GitHub URL, decision, revision and documented A04–A08 assurance scope.
Then recover the original **accepted** A04–A08 lane-by-lane SHA identities
from the preserved 04.06 reviewer-directed audit transcript and compare
each independently against the unchanged local preserved receipts, ACKs,
verifier attestations and verifier-parent acknowledgements. Only after
these comparisons may the trusted owner copy those approved identities
into the independent private release-only authority. Recomputing hashes
from whatever happens to be in the current protected tree and declaring
those hashes "accepted" is **not sufficient**: the source must be the
original reviewer-accepted A04–A08 evidence. If that independent baseline
cannot be recovered reliably, **STOP; no release**. Do not invent lane
digests. This procedure reuses the original 04 audit evidence and
single-owner T2 trust; it does not add a second certification programme.

The release-only adapter checks exact fixed GitHub review body digest,
frozen matrix digest and each of the four separately admitted original
identity chains. Its authority file is necessary but cannot substitute
for independently obtaining the approved original identities.


## F04: failed parent fsync after successful directory promotion

Linux no-replace rename may have made the complete 0600 report/receipt pair
visible **before** the parent-directory fsync fails. A failed fsync returns
only \`RELEASE_BLOCKED\` and must not be converted into success. The owner
must stop; no automatic or manual retry, cleanup, overwrite, recalc or
second release is authorised under this one-use decision.

The separately provided \`reconcile_private_release()\` is a read-only
local diagnosis, not an admission or release function. Invoke only through a
trusted, non-disclosing local procedure. It checks 0700 owner custody,
canonical 0600 report and receipt bytes, SHA-256, byte length, owner UID,
study/attempt and disclosure revision consistency. It returns one of:
\`NO_COMMITTED_BUNDLE\`, \`HOLD_STAGED_ATTEMPT\`,
\`HOLD_COMMITTED_BUNDLE_FSYNC_UNCONFIRMED\`, or
\`HOLD_UNVERIFIED_PRIVATE_BUNDLE\`. None is PASS. In particular, a visible,
fully matching committed bundle still cannot prove the crashed
parent-directory fsync completed. Preserve the existing files and return
the exact non-disclosing custody state to Conversation 00 if additional
recovery or disclosure action is desired. No repaired success claim.


## Independently frozen 04.06 original-chain identities — F01 correction

The 04.06 Google Drive handoff *SignalForge | 04 — Backtesting & Validation — Chat Handoff*
(file ID \`15Y43q6mznL5CidEZaRdeNTg1DpE_6vDn5FPAaYCy3XQ\`) preserves
16 **non-economic** A05/A07 SHA-256 values: original worker receipt,
producer ACK, source-replay attestation and verifier ACK for each frozen
OHLC/OLHC × REFERENCE_RAW/ADVERSE_RAW lane. They were recorded from the
reviewer-directed original preserved-byte audit, not from the new disclosure
owner record. These accepted digests are now **pinned separately in the
source** as \`ACCEPTED_ORIGINAL_SET_IDENTITIES\`. Production authority
admission requires exact equality with that independently reviewed map,
then exact equality again with current authenticated original saved bytes.
A substituted yet well-formed owner-record digest is therefore denied.

For the source-to-review authority chain, the accepted 04 GitHub comment
body SHA-256 is \`c872e72d5fa3829ca4c150e152c83a8030434a533c19c4ed28ce11163d540390\`
and matrix SHA-256 is \`e9071d96756e2274423550424471b5ac1f6b70d6b83b197ac43675be8515a0a5\`.
The trusted owner may independently reproduce these values with an
authenticated GitHub GET and literal UTF-8 byte hashing, compare them
with the pinned source and read back the 04 Drive source. No additional
public infrastructure, historical rerun or external upload is necessary.
