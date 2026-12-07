# SF-308 — Bounded private IS-only disclosure adapter

**Status:** implementation candidate only. This file never authorises private release.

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
