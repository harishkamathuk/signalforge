# SF-308 — external revision authority COR (owner-approved)

**Authority:** [owner historical study #7486985770](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7486985770) and [specific COR #7487250978](https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7487250978). This document is the narrow activation interface only; Stage 4–6 scientific, custody and test evidence are unchanged.

## Fixed trust anchor (single-user T2, not PKI)

The trusted local owner creates ONE authority document **after** the accepted activation PR is merged and the final clean executable/verifier revision(s) are known. Path is fixed by the checked-in `sf308_external_revision_authority.py` module to `pwd.getpwuid(os.getuid()).pw_dir/.config/signalforge/sf308-protected-v2-authority.json`. There is **no** user-selected authority path, environment override, network lookup, repository fallback, or implicit creation. The owner-UID directory must be 0700 and the regular file must be 0600, single-linked, owned by that UID, nonsymlink and canonical UTF-8 JSON with trailing newline. In this T2 model the trusted owner controls that namespace; **this is not cryptographic third-party host attestation**, and an attacker with the owner's UID is outside the trust boundary.

The authority document requires EXACT fields:
`schema` = `sf308-external-owner-revision-authority-v1`;
`owner_decision` and `corrective_decision` = the two exact GitHub comments above;
`execution_revision` and `verifier_revision` = exact final independently approved 40-hex clean Git SHAs;
`owner_uid` = operating user;
`study_id` = `SF308_HISTORICAL_IS_GROSS_R_V1`;
`source_generation` = `generation-0001`;
`source_audit_sha256`, `source_report_sha256`, `source_dataset_sha256`, `source_five_minute_sha256` = existing frozen SF-088 constants;
`source_path` = the exact repository-native fixed SF-088 evidence root;
`matrix_sha256` = digest of the unchanged source-controlled original study matrix file;
`actions` exactly `[RUN_ONE_PROTECTED_V2_SCENARIO, VERIFY_SAVED_SET_SOURCE_REPLAY_ONLY, VERIFY_FOUR_SAVED_SETS_ONLY]`;
UTC `not_before` and `expires_at` (maximum 24-hour validity); and `revoked: false`.

Revocation is sticky: the local owner creates `sf308-protected-v2-authority.revoked` in the same private directory to deny all subsequent operations; no automatic reissue or retry. All admission reads verify canonical exact bytes, owner/permissions, fixed identity/source, matrix digest, approved revision for the action, validity, owner-UID and the absence of the revocation marker. Any mismatch denies before protected source access. A dirty checkout fails through the existing guarded `_checkout` path.

This record **only** approves specific execution/verifier revisions. Every protected scenario worker still needs a distinct fresh one-use execution grant; detached verification needs a separate set-specific one-use verification permit with immutable committed receipt/ACK and nonce/scope. The record alone never launches a historical computation, creates or consumes a permit, discloses economics or opens OOS.

## Final-FIN and local admission

No `final HEAD` or self-referential digest is embedded in the same commit as the authority code. The independent owner creates the external authority **only after** exact-HEAD 04 ACCEPT, CI, merge and postmerge readback. The executing/verifying revision fields are checked against the clean running checkout. An owner-provided permit with different revision/decision/UID/matrix/source is denied.

The actual WSL host (not GitHub CI or this cloud session) must independently establish protected source identity under applicable guards, owner-UID source and root custody, effective cgroup/RLIMIT CPU 3600s, wall 5400s plus cleanup, 3GiB RAM, zero swap, 64 tasks, 4GiB address-space and 512MiB file cap for each scope, host reserve, phase telemetry and safe termination. Four workers and four independent detached verifiers are strictly sequential. Host capacity was previously near its memory ceiling; insufficient/uncertain headroom is STOP, not permission to raise limits. First failed/uncertain admission/verification consumes applicable permit and permanently halts the study. No automatic retry or alternative 90-day variant.

**Local operator minimum:** (1) `git status --porcelain` empty and `git rev-parse HEAD` equals the exact owner-approved merge revision, (2) create and check a fresh native-filesystem 0700 authority directory and 0600 record using the fixed schema and read-only frozen matrix digest, with explicit owner acceptance of its final revision values, (3) independently confirm the record with `approved_authority(actual_head, EXECUTE)` and `approved_authority(actual_head, VERIFY)` without loading protected source bytes, (4) check source/host preflight under the guarded admission design before any source read, (5) create four one-use execution and four per-set one-use verification permits at the authorised moments and run in registered order, (6) retain all private receipts, attestations, evidence and telemetry for 04 authentic scientific review, public status coarse and non-economic only. Never copy a ChatGPT-generated or GitHub-stored unsigned grant as if it were already an authenticated local owner record.

## Non-goals and retained boundaries

No scientific-method change, strategy tuning, new simulator, general permission framework, database, service or PKI. Existing v1–v4 historical roots immutable; ADR-011 strict UNKNOWN != PASS; T09b UNPROVEN_NOT_PASS; 365-day primary and 90-day deferred; IS WITHHELD and OOS SEALED. #308 OPEN, no Gate E/PAPER/live. Reuse accepted Stage 4–6 evidence; conduct only exact-delta tests and independent 04 security/science REV.
