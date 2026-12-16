# SF-335 admission correction: scope, evidence and decisions

Related: #335, #355, #357; original adapter PR #353. This document concerns
software-only correction, not an authentic access grant or a completed #357
proportionality review. The previous generic authentic denial has no established
cause. A consumed marker establishes claim reached, not completed admission.

## Delivered behaviour

Fixed startup stages separate configuration/authority, software hashing/staging,
claim/resources, saved evidence, candles, projection, backend, final software and
frontend readiness. Fixed failure categories preserve the originating timeout,
resource or consumed-grant reason across exception boundaries. Other categories
identify the failed family, not a particular damaged file or scientific cause.
No raw exception, protected payload, source identity or child stderr is logged.
Private stage records include wall time, Python-process CPU (child CPU excluded),
process peak RSS and cumulative debited reads/bytes. No per-file trace or new
telemetry service. The fixed console vocabulary is safe coarse operational
status; numerical records remain private. Diagnostics are required before
consumption, and storage failure denies; an unavailable terminal write cannot
replace an earlier failure category. Earlier fsynced START/COMPLETE records
survive where the OS/filesystem permits, not through every hard failure.

The URL now follows actual staged Node process readiness, its token-authenticated
Python health check and an HTML route probe. A random process-specific challenge
prevents an unrelated listener on 4174 satisfying readiness. Health probes do not
read or refresh the admitted view. Final software checks and the original
nonrenewable deadline still apply. Child stdout/stderr remain suppressed because
capturing arbitrary request/response messages adds disclosure risk; safe stage,
exit status and readiness are retained instead. Shutdown terminates the owned
process group, reaps the child, closes the view/backend, releases the lock and
removes temporary software. Consumption markers are never removed.

## Cost and proportionality review

| Control | Actual code observation | Smallest disposition |
|---|---|---|
| Repeated software hashes | Initial runtime and final runtime hashes; stage_output hashes source and copy, final stage is hashed again. These reread the same immutable-software candidate to detect intervening substitution. | Retain in this correction. A reviewed immutable staged executable closure could reduce repeat work, but needs an explicit identity-contract decision and counterexamples before removal. |
| Repeated evidence validation | `_read_lane` reads each pinned lane component once, invokes saved structural verification, then decodes result/source/strict again for selection/identity. Parsing is duplicated; repeated full historical disk reads were not established. | Candidate optimisation is a reviewed verifier API returning validated decoded records. Do not remove scientific verification or cache unqualified payloads as a quick fix. |
| Fixed CPU/startup limits | Current 120-second maxima are binding policy; the authentic failure is not known to be a timeout. Python CPU ceilings are cumulative process usage. | Measure first with new diagnostics; separate resource-policy decision under #357 if actual evidence warrants a change. No ceiling change here. |
| Remote approval lease | Existing authority checks owner comment/merge and periodically renews serving authority. Availability depends on network. | Retain. A trusted local signed/offline revocation model is a material authority decision, not a routine diagnostic correction. |
| Claim before technical failure | Original IO must never precede claim. Resource setup, original checks and later application startup can still fail after claim. | Retain single use. Reordering reversible preflight before claim or granting bounded recovery could help; restart/recovery policy must be explicitly decided. |
| Retained qualification | Source/custody/candle qualification and selected decision are separate from the newly changed software/runtime identity. | Preserve original qualification. Review only affected assurances; no default repeat of expensive original reads. |

A synthetic microbenchmark writing/fsyncing 20 empty stage records on the local
filesystem took 0.040692 seconds, with 0.040381 seconds attributed to diagnostic
record I/O. This is measured diagnostic overhead for that run, not original
admission overhead, worst-case disk latency or proof of budget fit. Record count
is bounded by the fixed startup stages, not dataset size. No authentic timings
were collected. Synthetic startup passes do not resolve original feasibility.

## Consolidated material decision request

After exact revision review/merge, retain the same selected decision and
immutable offline qualification. Ask 04 which accepted assurances are affected
by the diagnostic/readiness change; reuse unaffected source/audit/custody/candle
qualification. Qualify new software, installation, output and runtime identity
synthetically. A new exact scope must bind the merged revision/runtime and a
fresh explicitly authorised slot/commitment; the old grant remains consumed.
No new source read or preparation run follows from these recommendations.

If measurements later show budget or restart policy prevents useful inspection,
00 should decide one bounded policy correction informed by #357. Do not combine
that decision with a purported discovery of timeout or corrupt evidence. No
policy change is required to implement the delivered observability correction.

## Validation and adoption

Focused tests cover confidentiality, stage persistence, actual SIGALRM after
claim, CPU-vs-wall categories, diagnostic-write failure, pre/post-claim denials,
resource restoration, consumed marker preservation, wrong-instance readiness,
and service/child startup. Existing scientific/integrity tests stay unchanged.
The connected Chromium proof now drives the actual launcher with generated
four-lane science. Only historical trust/remote approval and local installation
fingerprint are substituted in the test process; actual pinned synthetic reads,
claim, limits, journal, staging, Node, backend, readiness and browser remain real.
The independent runtime_proof still tests the real installation fingerprint.
There is no production fixture or bypass flag.

Use the README's synthetic setup/tests in a separate reviewed checkout. A local
build copied two static assets from group-writable public files; the generated
copies needed targeted `go-w` correction before the existing output guard passed.
No source files or guard predicates were weakened. This is a setup-repeatability
limitation tracked by #355, not an authentic qualification result. Do not modify
the frozen consumed-grant installation in place or invoke its launcher again.
Actual acceptance, CI and exact-head review results belong in the PR delivery
record. #335, #355, #357 and #308 remain open; no merge or authentic success is
claimed by this implementation.
