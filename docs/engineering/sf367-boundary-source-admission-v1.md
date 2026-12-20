# SF367 Boundary-aware IS Source Admission V1 — Proposed Contract

**Document revision:** 2.1 (complete revision 2 incorporating the targeted 04.65 HOLD clarifications of 18 December 2026)
**Status:** PROPOSED / NOT APPROVED; SF367 F01 OPEN; Stage 4.6 HOLD
**Review baseline:** `b95801f1ea330cb8eb24a77bd3af36ee04be0147`
**Owner:** 04 integrated research delivery; independent review: 04.65; material authority: 00
**Scope:** Authentic LOCAL candle-source admission for the *existing* qualified SF365 IS study, subject to subsequent exact binding and explicit owner authority. No source execution or population authority is conferred by this document.

## 0. Precedence and prohibitions

The accepted [SF335 standing-local contract](https://github.com/harishkamathuk/signalforge/blob/b95801f1ea330cb8eb24a77bd3af36ee04be0147/docs/engineering/sf335-standing-local-inspection-v1.md), [SF367 chart contract](https://github.com/harishkamathuk/signalforge/blob/b95801f1ea330cb8eb24a77bd3af36ee04be0147/docs/engineering/sf367-minimum-chart-v1.md), [SF367 issue](https://github.com/harishkamathuk/signalforge/issues/367), and [SF357 owner standing authority](https://github.com/harishkamathuk/signalforge/issues/357#issuecomment-7636000049) remain controlling until this specific amendment is independently accepted and expressly authorised by 00. No implied modification of existing v1 selections, single-case restrictions, accepted publication limits, study provenance, data qualification, category/lifecycle rules, chart API/wire, chart persistence or disclosure matrices.

G6 consumed; OOS SEALED; UNKNOWN != PASS; T09b UNPROVEN_NOT_PASS; `execution_valid=false`; modeled R WITHHELD. No new historical execution, replay, permit reuse, strategy changes, requalification, original market acquisition, PAPER/live, OOS economic interpretation/disclosure, unapproved mixed-container reads, bulk publication, implementation or merge.

**Scientific boundary:** `IS_START <= minute < IS_END`. Neither a candle starting at `IS_END` nor any OOS-derived reason, price, return, exit or economic summary is admitted. A parent chunk intersecting OOS is a *mixed container*, not itself an authorised IS source.

## 1. Problem and bounded solution

F01's owner-reported preliminary LOCAL coverage classification was `INVENTORY_STRUCTURE=PASS`, `MINIMUM_CONTEXT_GAPS=PRESENT`, `CONTEXT_DEPENDENT_COVERAGE=PRESENT`, `ALL_ELIGIBLE_CONTEXT_ENVELOPES_COVERED=NO`, `COVERAGE_CLASSIFICATION_RECONCILED=PASS`. This proves limitations of *wholly IS chunk admission*, not absence of original candles or sufficiency of alternative source authority. Exact study binding, exact lifecycle context, and complete eligible coverage remain unverified. Raw candle payloads were not read during that assessment.

The proposed change adds **one versioned internal boundary-aware source admission path** alongside unchanged wholly IS admission. It authenticates an exact original parent and structurally isolates its permitted IS records before economic decoding, then returns the existing validated IS candle representation. No new database, GUI, public wire, bulk-import command or standalone diagnostic utility.

## BA01 — Authority, exact parent binding and size-evidence policy [BA-F02 HIGH; BA-F04 MEDIUM]

Before opening a mixed-container payload, require an independently accepted binding between:
1. Existing authentic SF365 study, its four exact lane/run identities and current retained scientific qualification.
2. Accepted source generation, frozen diagnostic identity, independent original audit, evidence manifest, canonical acquisition-plan chunk index/identity and its exact `[chunk_start, chunk_end)` and source request parameters.
3. Independently pinned **parent raw SHA-256** from accepted evidence (not computed solely from the candidate, its sidecar, file name, or caller input), permitted IS intersection, versioned projector identity, and qualification/permission status.
4. Exact expected source bytes membership, immutable source root and existing owner-private file checks; recheck relevant authority before and after access and before any publication.

**Size-evidence branch A — preferred:** When the accepted independent evidence actually contains parent byte length, bind that exact length in the approved admission record and use the existing `PinnedFileRef` / `ApprovedReader` size+SHA-256 controls unchanged. An observed current file length is not a historical size pin.

**Size-evidence branch B — alternative, conditional:** If no independently retained historical byte length exists, an explicit **00 approval naming this branch** is required. Authenticate the candidate by its *independently pinned raw SHA-256*, while using the size observed on a securely opened regular-file descriptor solely for **bounded resource admission**, not as evidence of historical size. Preflight `fstat` size against the per-component and aggregate ceilings *before allocating or reading*, debit actual attempted bytes and reads, enforce exact-length bounded EOF checks, stable descriptor identity/mode/owner/link count/size/mtime/ctime, no-follow descriptor-relative access and a final digest match. Never fabricate or persist the descriptor-observed size as an independently established historical pin. Any change to these checks requires separate review of the narrowly extended private reader; do not alter its existing v1 semantics or generalise this fallback to other file types.

Without independent raw digest or approved applicable size-evidence branch, **deny admission**. Parent semantic hash in a sidecar is not a substitute for the independent raw digest. No claim of authentic study linkage follows from a unique chart study, matching timestamps, or a reused single-case qualification alone.

## BA02 — Pinned-byte authentication and timestamp-first selective parsing [BA-F01 HIGH; BA-F05 MEDIUM]

A specially reviewed bounded projector MUST:
1. Under existing owner-private descriptor/path/authority controls, open only specifically admitted parent chunks and authenticate the **complete pinned parent byte sequence** before accepting any projected content. Complete hash includes excluded bytes but confers no authority to interpret OOS economics.
2. Validate whole-document envelope, syntax, record boundaries, multiplicity of required fields, canonical timestamp field types and strict structural consistency. Maintain finite depth, token-length, record-count and work ceilings.
3. For every candle record, **structurally locate and validate its timestamp before economic decoding or OHLCV object construction**, regardless of JSON member order. When timestamp is last, keep preceding economic token spans *opaque and bounded*; skip them entirely when outside the IS intersection.
4. Only for timestamps within the canonical permitted intersection decode the original price/volume tokens and invoke existing permitted-field validation. Excluded records MUST NOT enter a general candle constructor, Decimal/numeric converter, OHLC validator, indicator calculation, serializer or economics-bearing diagnostic.
5. Reject duplicate or ambiguous timestamp keys, malformed structural tokens, timestamp/value type violations, unbounded opaque spans and violations anywhere in the original response; excluded numeric values are syntactically skipped, **not numerically parsed or economically validated**.
6. Release no projection until full authentication, structure checks, IS completeness and independent provenance checks pass. Fail closed on changed authority or source.

**Explicitly unsuitable unchanged:** `parse_delta_candles_response(DeltaRawCapture)` and whole-response `json.loads`/generic object deserialisation followed by timestamp filtering. The current `read_candle_window` uses the former only for *wholly IS* chunks; retain that established path unchanged.

**Zero-excluded-decoding proof is a required gate, not an assertion.** Fictional tests instrument the *actual parser and all economic conversion/validation/construction entrypoints* (including alternate/generic deserialisation routes). The instrumentation MUST establish **zero** excluded OHLCV numeric conversions, candle constructions and OHLC validations, including timestamp-last, reordered/duplicated fields, malformed excluded values, and mixed IS/OOS parents. Reviewers MUST inspect the source and dependency call graph to rule out uninstrumented generic deserialisation bypass. Sentinel output tests alone cannot satisfy BA-F01.

The implementation need not avoid reading excluded **opaque bytes** to hash or structurally parse the parent. It MUST avoid numeric interpretation and economic materialisation of those bytes; no logs or diagnostics may contain their contents.

## BA03 — Exact IS intersection, fidelity and completeness [BA-F03 MEDIUM]

For the accepted canonical parent chunk `[C_start,C_end)`, set `L=max(C_start,IS_START)` and `U=min(C_end,IS_END)`; require `L<U`. Only candle buckets with `L <= t < U` are eligible. The minute beginning at `IS_END` is excluded.

Require every expected UTC one-minute grid timestamp **exactly once** in this intersection, no gaps, duplicates, conflicts, out-of-grid entries or overlapping projected minutes across parents. Validate source timestamp encoding and exact intended UTC semantics. For IS records only, require finite positive exact-decimal OHLC, existing OHLC order, existing integral/nonnegative volume rules and unchanged source units/disclosure masks; preserve original lexical price semantics where supported by source and by the accepted chart contract. Do not interpolate, normalise, backfill, repair, infer strategy events or silently shorten context. Reject inconsistencies between sidecar declared counts/identity and independently accepted source records. An excluded record's economic value is never used to decide validity of IS fields.

For a requested chart window, perform existing full contiguous context validation after assembling authorised chunks. Failure to supply the exact required context yields an explicit supported disposition or denial under the existing API contract; never a fabricated chart.

## BA04 — Independent provenance, dual digests and qualification lifecycle [BA-F02 HIGH]

The **closed private lineage record** MUST bind: admission schema and projector revision, exact accepted study/source/qualification identity, audit and frozen diagnostic identity, independent evidence manifest identity, canonical parent index/interval/request identity, independently pinned raw SHA-256, the *chosen size-evidence policy* (historical pinned size vs descriptor-observed resource size), exact projected intersection, ordered IS-only semantic SHA-256, completeness result and current authority/invalidation identity. Where parent byte length is descriptor-observed under branch B, mark it as **operational observation only**, not historical proof.

Maintain distinct digests:
- **Parent raw digest:** proves complete pinned source bytes against independently accepted evidence. Full parent *semantic* digest is not recomputed or claimed by this projector.
- **IS semantic digest:** hashes ordered permitted minute timestamps and exact admitted candle semantics using a versioned canonical encoding, independent of excluded economic bytes.
- **Private derivation/lineage identity:** binds admission and source ancestry; two separately accepted parents may have different lineage hashes despite equivalent IS content.

**Non-interference:** With fictional, independently pinned parents A/B having identical IS candles and differing excluded economic values, emitted IS candle fields and ordered IS semantic digest MUST match exactly. Private parent lineage may differ. No OOS data, price, digest-derived indicator or reason may enter chart output, persisted chart rows, user-visible statuses or ordinary logs.

The derived digest is reproducibility evidence, not new qualification. Existing qualification invalidation and monotonic revocation apply to all dependent projections and chart reads. Accepted parent proof and retained source qualification MUST be explicitly bridged for the new projection contract; no automatic transfer of single-case authority to an expanded population.

## BA05 — Versioned internal admission and unchanged external architecture [BA-F04 MEDIUM]

Define a minimal **internal closed discriminator** (working schema `sf367-boundary-is-source-admission-v1`) for a validated parent binding, size policy, projector revision, exact IS interval and private derived lineage. Unknown or ambiguous variants deny; there is no downgrade to v1.

Existing `sf335-standing-local-selection-v1`, `read_candle_window` wholly IS logic, private receipt/qualification authority, SF365 inventory and SF367 chart tables, masks, endpoints and retrieval semantics remain unchanged. Existing v1 scope MUST NOT silently gain mixed-parent permission by optional fields, configuration overrides or loose parsing.

Once approved, a common internal candle admission interface returns exact IS content; the chart publisher consumes only that validated interface. Keep the bounded projector inside existing source/admission modules; no new long-lived service or separate CLI. After authorised committed persistence, status/reconciliation/restart use the existing persisted chart and authority gates without rereading original parents. This proposal alone authorises neither persistence nor bulk population.

## BA06 — Finite resources, diagnostics, atomic failure and recovery [BA-F05 MEDIUM]

Every new mixed-parent read MUST respect applicable *stricter* existing caps; proposed maximum ceilings, not entitlements:
- Per source component: **512 MiB**.
- Aggregate original reads per bounded operation: **2 GiB**, including repeated reads.
- Process address space: **4 GiB**.
- CPU: **600 seconds**.
- Wall: **600 seconds**.

Set explicit versioned **finite** limits for parser nesting, token size, record count, opaque-span retention and cumulative work. Exact concrete sublimits and measurement method require implementation-stage review against the canonical source shape; missing limits deny rather than default to unbounded work. Preflight resource checks, bounds through hash/parsing, and timeouts must be enforceable rather than advisory. Never weaken the narrower current 42–44-file single-case selection limits by interpreting the ceilings as expansion authority.

Return only fixed coarse error categories, without mixed-content snippets, input offsets that reveal private structure, economic values, raw library exceptions, SQL or filesystem paths, private digests, source identities or credentials in hosted logs, GUI or external channels. Permitted owner-private diagnostics remain governed by standing LOCAL authority. No partial projection, partial shared-candle publication, automatic repair, fallback to generic parser, or opportunistic source access on errors. Existing lock, immutable insert, uncertain-commit and fresh reconciliation requirements apply to later separately authorised publication.

## BA06A — Trusted LOCAL resource policy V1 (00-approved amendment; 04.65/FIN pending)

**Binding direction:** [APPROVE_SF367_TRUSTED_LOCAL_RESOURCE_POLICY_V1](https://github.com/harishkamathuk/signalforge/issues/367#issuecomment-7894762002), with [preceding REC](https://github.com/harishkamathuk/signalforge/issues/367#issuecomment-7894753843). This BA06 amendment supersedes its numerical workload ceilings **solely for the already-authorised one-additional-representative owner-private LOCAL path** after independent review and FIN. It does not confer new scientific source, chart, database, historical execution, population, legacy-viewer or protected-execution authority. All clauses not expressly amended continue to govern.

**Read policy and security:** Count actual authorised reads and bytes, including repeated reads and bounded control metadata, without using the prior 2-GiB aggregate/42–44-read limits as rejection criteria in this one path. Retain exact per-file membership, UID/private mode/no-follow/single-link enforcement, SHA-256 of the entire independently pinned raw parent, stable descriptor identity and no fabricated historical byte pin. Mixed-parent size is descriptor-observed operational telemetry only. The parent is copied in bounded chunks into an anonymous Linux memfd while computing its pinned raw SHA-256. Validate stable original descriptor metadata, exact file length and digest **before** economic decoding; seal the anonymous fd against writes, growth, shrinkage and seal removal, and verify those kernel seals before projecting from its read-only mapping. Never map mutable source bytes directly: final digest/metadata checks alone cannot undo prohibited decoding or prevent SIGBUS on concurrent truncation. The sealed snapshot is operational storage, not a historical source or additional qualification. No fallback to an unsealed/mutable source, different case, generic JSON decoder or excluded-price conversion.

**Operational safeguards:** The trusted LOCAL path uses normal OS memory management, bounded-chunk snapshot copying and finite timestamp-first structural parsing with checked owner interruption (Ctrl-C), instead of arbitrary fixed address-space, CPU and wall deadlines. A failure to allocate or seal a snapshot fails closed; no mutable-mapping fallback is allowed. Preserve the existing parser's strict 1,024-byte scalar-token and 200,000-record ceilings, exact minute grid and selected 6–120-minute chart context. Keep malformed/unbounded structure fail closed; map or memory allocation failure is operational exhaustion, not scientific invalidity. Count each bounded metadata/saved-evidence read and parent open once; separately meter actual parent bytes copied and hashed, completed snapshot verification bytes, and completed structural-pass bytes. The latter are logical completed-work measurements, **not** extra physical disk reads, and unfinished work may have only partial counters. Only the owner-private TTY may show fixed stages and these private resource counters. Precommit operational resource exhaustion and operator interruption receive distinct fixed, non-economic CLI categories; scientific failure remains generic. Any post-registration uncertain commit retains the existing mandatory reconcile-before-retry classification. Never emit private metrics into hosted logs, public statuses, Atlas or CI.

**Preservation and delivery:** Existing `ReadBudget`, legacy standing-SF335 creation/view, protected scientific execution and the historical single-case selection remain untouched; the original retained selection is not requalified or repinned. Same qualification/authority guard, four-lane admission, source manifest, IS/OOS exclusion, masks, immutable registration, PostgreSQL transaction, reconciliation and no-partial-publication requirements apply. Test overflow past old aggregate/read counts without large synthetic allocations; malformed/digest changed parent, zero excluded economics decoding, cancellation, qualification loss and recovery. Obtain independent 04.65 normative+code review, DoD, FIN and separate authentic LOCAL gates before any retry.

## 2. Mandatory independent verification matrix (fictional only before owner authority)

| Case | Acceptance |
| --- | --- |
| Leading and trailing boundary-crossing chunks | Exact canonical intersection and complete IS minutes |
| Exact IS_END and minute immediately outside | Excluded; no economic decode |
| Timestamp last / arbitrary member ordering | Membership established before conversion; zero excluded conversions |
| Duplicate timestamp keys / missing / off-grid / conflicting IS minute | Denial; no partial output |
| Malformed excluded numeric field with structurally valid JSON | No economic validation of excluded value; no leak |
| Malformed global structure, oversized token, excessive nesting, records, bytes or work | Bounded denial; fixed status |
| Independently pinned parents identical IS but differing OOS economics | Same IS semantic digest/fields; independently bound private lineage may differ |
| Instrumented excluded economic conversion, OHLC validation and candle constructors | Exactly zero excluded calls on *every* path; source/dependency review excludes bypass |
| Parent digest mismatch | Denial; no projection |
| Independent historical size available | Exact pinned size+digest enforced |
| No independent size pin and no specific 00 branch-B authority | Denial |
| Branch B if later authorised | Descriptor-observed size bounded, stable and explicitly nonhistorical; independent digest required |
| Qualification revoked between preflight/read/publication | Denial; affected persisted retrieval fails closed |
| Deterministic rerun | Byte-stable authorised IS semantics, reproducible private lineage |
| Restart/status after prior committed publication | No original mixed-parent reads |
| Wholly IS v1 and current single-case path | Unchanged regression behaviour |
| Interrupt/conflict/uncertain commit | No partial publication; exact reconcile before any retry |

Independent 04.65 REV must inspect the **entire exact artifact** and relevant code contracts. A passing synthetic test cannot establish original historical authority, qualification of expanded source intervals or actual private deployment readiness.

## 3. Open gates and owner decision

**BA-F01 HIGH:** structural parser architecture and zero excluded economic decoding must be proven through instrumentation **and** independent parser/source call-graph review; not yet implemented or accepted.

**BA-F02 HIGH:** independent historical raw size pins are **NOT ESTABLISHED**. Branch B is only a proposed alternative; it needs express 00 approval, targeted private-reader review and tests. Neither candidate-file `stat` nor sidecar content is acceptable as a fabricated historical size pin. Independent raw digest provenance for the exact parents remains an explicit prerequisite.

**BA-F03–F05:** contract clauses proposed; independent closure outstanding.

Other outstanding prerequisites: exact study/qualification/source bridging, actual lifecycle chart windows, complete eligible coverage and bulk population authority. Owner 00 must explicitly authorise **bounded complete mixed-container byte authentication, structural timestamp parsing, IS-only economic projection, and size branch B if selected**, *after* focused independent scientific/security acceptance and before authentic mixed-container access. Ordinary standing LOCAL authority does not silently extend to this newly defined source operation.

## 4. Review route and next step

**COR delivery:** full versioned contract made available for targeted 04.65 review; documentation only. 04.65 returns ACCEPT / MODIFY / HOLD with exact BA-F01–F05 disposition. Then 00 decides the material exception. Only then may a separate authorised implementation, fictional CI, independent review, FIN, and representative bounded LOCAL acceptance be scheduled. Preserve SF367 F01 OPEN and Stage 4.6 HOLD. No code implementation, source access, schema/API modification, protected execution, merge, or population in this contract increment.
