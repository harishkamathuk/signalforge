# SF367 population saved-evidence admission v1

**Status: PROPOSED; fictional prototype only; scientific adoption HOLD.**
Baseline: `ff0577d2d70feaad9da3318b131cc831f3db50c7`.
Authority: [00 MODIFY / conditional design authority](https://github.com/harishkamathuk/signalforge/issues/367#issuecomment-7916776871),
within the [consolidated increment](https://github.com/harishkamathuk/signalforge/issues/367#issuecomment-7916372762).
Targeted independent scientific review: **04.66**, then explicit 00 acceptance.
This document grants no authentic admission, source access or publication authority.

**Integration update:** [00 conditional integration direction](https://github.com/harishkamathuk/signalforge/issues/367#issuecomment-7919480818) accepts the normative direction for fictional integration after the exact-revision 04.65 T1 review. The [integrated delta](sf367-population-integration-v1.md) now specifies that implementation; scientific adoption remains PROPOSED and requires integrated 04.66 review.

## Exact proposed normative delta

Append the following population-only exception to SF367 minimum chart §1's
private-join/admission requirements and boundary-source admission's saved-cohort
requirements. It does not supersede prior representative acceptance or alter the
SF308 scientific qualification contract, G1–G4, or historical source qualification.

1. **Separate assurance.** Population admission MUST use the versioned contract
   `sf367-population-saved-admission-v1`. Its eventual integrated verdict is
   `POPULATION_IS_STRUCTURAL_AND_ELIGIBLE_ECONOMICS_VERIFIED_V1`, never legacy
   `COMPLETE`. It MUST state `oos_economic_consistency=NOT_VERIFIED`,
   `full_window_r_reconciliation=NOT_VERIFIED`, `oos=SEALED`,
   `execution_valid=false` and modeled R WITHHELD. NOT_VERIFIED is an assurance
   limitation; SEALED is a confidentiality restriction. Neither asserts OOS
   correctness. Existing qualification, receipts and legacy verdicts are not
   retroactively relabelled. No persistence, API or Atlas population claim may
   omit these distinctions.
2. **Authentication before projection.** Independently pinned complete component
   bytes for all four lanes MUST pass existing exact source/run/strategy/profile,
   worker receipt, parent ACK, consumption-record, detached attestation, file
   membership, inactive-marker and current qualification/authority checks before
   the integrated verdict. Verify companion hashes and raw canonical run/result,
   legacy-result and oracle identities. Caller-supplied matching hashes alone are
   not custody, scientific qualification or anti-selection proof. Missing any
   required independent identity/proof denies; no alternate root, lane or receipt.
3. **Canonical identity with opaque economics.** Parse only the existing tagged
   canonical grammar. Validate exact UTF-8, canonical escapes, sorted unique map
   keys, tags/arities, integer spelling, finite canonical decimal spelling,
   framing and exact byte reconstruction. Decimal canonical spelling MUST match
   the legacy verifier's precision-28 fixed-point normalization; use lexical
   validation, never Decimal/float conversion on excluded tokens. Reconstruct
   identity using those exact canonical tokens, with existing domain separation
   and newline rules. Unsorted/duplicate keys, invalid tags, noncanonical or
   nonfinite decimals, malformed UTF-8 and trailing bytes deny source integrity.
   Invalid source syntax is not an economic assessment. Every numeric token
   remains opaque initially; interpret integers only at explicit structural
   metadata paths. Known economic strings also remain opaque canonical bytes.
4. **All-window structure and causality.** Retain complete non-economic checks:
   source grids and quality counts, strict producer/proof bindings and E/I/?
   masks, observed counts, completeness/failure markers, lifecycle order and
   uniqueness, one-active-state history, entry/expiry/cutoff chronology, terminal
   active state, holding spans, blocked-decision dependency/state, trace order,
   action labels, action counts and outcome/action correspondence. Reconcile the
   complete admitted IS oracle and four-lane partition without deriving it from
   economic values. Preserve independent source and custody failures as denial.
   Unknown required structures deny, not partial success. Metadata determining
   eligibility MUST itself be authenticated and independently validated.
5. **Eligibility before economics.** Only an independently validated supported
   IS-contained lifecycle may undergo price, risk, R, slippage, saved-action or
   trace-level numeric consistency checks. Entry/exit/invalidation are opening
   buckets; completed-minute expiry requires separately verified exclusive
   boundary semantics. Cross-boundary or incomplete lifecycles remain censored
   unless an independently established allowed IS disposition exists; never
   promote a partial trade. The prototype conservatively censors terminal times
   at the split. BLOCKED requires an authenticated causal blocker, not its
   economics or eventual economic outcome. Preserve legitimate no-fill nulls.
6. **Economic noninterference.** Excluded lifecycle/trace prices and R MUST NOT
   be converted, compared, evaluated, used for eligibility/selection, logged,
   persisted as economics or disclosed. All-window trace ownership MUST be
   determined from validated action order and lifecycle metadata before numeric
   conversion; ambiguous ownership denies. For otherwise independently
   authenticated, structurally valid inputs differing only in excluded economic
   values, eligible IS dispositions and IS numerical checks MUST be identical.
   Changing bytes without the corresponding independent authentication MUST
   deny. Malformed canonical syntax, nullability/type contradictions and failed
   source-integrity proofs may still deny, without revealing excluded values.
7. **Resources and failure.** Use the applicable pinned component byte budget;
   do not invent a historical size pin or weaken an existing resource policy.
   Check cancellation/authority through parsing and before return. Excessive
   nesting, allocation failure, malformed/unknown structures and lost authority
   yield fixed non-economic denial, with no partial verdict. Discard temporary
   decoded graphs on failure/termination; Python cannot promise physical memory
   zeroization. No new disk cache or service is authorized.
8. **Adoption gate.** This exception is non-operative until targeted 04.66
   scientific review and subsequent explicit 00 acceptance. Legacy representative
   entry points MUST retain their original all-window verifier and accepted
   publication behavior. The fictional prototype MUST refuse authentic manifests
   and MUST NOT enter admission, registration, persistence, API or Atlas paths.

## Implemented technical proof and assurance boundary

- `signalforge/explorer/population_canonical.py` implements a tagged byte parser;
  JSON decoding is confined to non-economic strings, not whole documents.
  Economic numeric/string tokens are redacted opaque objects. Identity rebuilding
  hashes their exact canonical spellings without evaluating their values.
- `population_saved_prototype.py` provides an explicitly fictional **T1** harness.
  Its verdict is `FICTIONAL_POPULATION_T1_PROTOTYPE_V1`, with custody, OOS economic
  consistency and full-window R explicitly NOT_VERIFIED. It checks supplied pins,
  canonical identities, companions, source/strict structure, all-window lifecycle
  and trace causality, and contained candidate economics. A complete structural
  pass precedes a second pass for contained economics over the same immutable
  bytes. It refuses authentic
  manifests. It cannot emit the eventual integrated verdict in clause 1.
- `prospective_saved_verifier.py` shares structural checks through private hooks.
  Existing public callers supply no hooks and retain complete legacy economic
  verification. The experimental branch returns a separate internal token,
  never COMPLETE; legacy wrappers reject that token.

**Historical T1 boundary at `56a66f8`:** complete four-lane custody/ACK/consumption and
oracle admission through this new parser, authentic producer applicability,
population persistence/recovery or presentation were not demonstrated by the T1 checkpoint. The integrated fictional delta and its own tests address these separately. Existing custody checks are
unchanged, not replaced by caller-supplied hashes. The all-window structural core
is reused; this does not establish independent scientific acceptance of scoped
economic verification. No G1–G4 preservation claim may be inferred from these T1
tests alone. These are review prerequisites for the same consolidated increment,
not a second population publication mechanism.

## Focused implementation self-review

- **Numeric opacity:** interpreting every integer tag would decode excluded
  integer-valued economics. The parser now retains *all* numbers; only explicit
  count/span/proof paths are converted as metadata. String-valued economic
  fields also remain opaque. Mutation/construction-sentinel tests cover both.
- **Ordering:** checking one IS trade before discovering a later causal fault
  would violate admission-before-economics. A complete first structural pass
  now precedes the economic pass. Faults in OOS trace actions and source/strict
  counts produce zero economic conversions.
- **Trace ownership:** a terminal opening bucket and an exclusive expiry
  boundary have different ownership spans. Segment selection uses those spans;
  overlapping ambiguous owners deny rather than select by price.
- **Assurance leakage:** the shared structural core returns a separate internal
  prototype token. Legacy wrappers reject it; the external proof names custody,
  OOS economics and full-window R as NOT_VERIFIED. No operative caller was added.

## Fictional evidence and review matrix

`tests/unit/research/test_sf367_population_saved.py` uses existing invented
producer fixtures, not original historical inputs. It covers exact identity
compatibility, precision-28 canonical grammar, changed raw pins, invalid/reordered/
duplicate tags/keys, malformed excluded decimals, OOS price/R/trace mutation,
integer/string economic non-conversion, cross-boundary censoring, no-fill expiry,
fabricated causal blockers, invalid counts/actions, IS R contradiction, cancellation,
component budget denial and authentic-manifest refusal. Legacy verification still
rejects inconsistent OOS economics which the T1 prototype explicitly leaves
unverified. This difference is intentional and requires independent review.

04.66 must additionally assess the complete custody/oracle integration, all four
distinct lane identities, source-quality/strict proof negatives, unknown source
shapes, numeric-token/parser allocation behavior, blocked histories and ambiguous
trace ownership, and downstream immutable registration/recovery before adoption.
No authentic producer completeness, private feasibility statistics or publication
readiness is established by these fixtures.

G6 consumed; OOS SEALED; UNKNOWN != PASS; T09b UNPROVEN_NOT_PASS;
SF367 OPEN; F01 OPEN; Stage 4.6 HOLD.
