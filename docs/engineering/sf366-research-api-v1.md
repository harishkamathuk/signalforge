# SF-366 Research API v1

Owner decision [#335 / 7671410436](https://github.com/harishkamathuk/signalforge/issues/335#issuecomment-7671410436).
The local API evolves the existing Explorer transport; Atlas is the primary
GUI. This increment is categorical only; #367 charts, #335 authentic Atlas
integration and #373 retirement remain separate. No schema migration.

The v1 categorical wire remains unchanged by the separate approved
[SF-367 v2 chart extension](sf367-minimum-chart-v1.md). Its capability and
availability masks describe v1 only. No authentic cutover is implied.

## Local entry and identity

Run `python scripts/sf366_research_api.py --alias <public-alias> --store <canonical-store> --case <registered-case> --confirm-local-readiness`
with private server-side SF366_DATABASE_URL (restricted PostgreSQL reader) and
SF366_API_TOKEN (64 lowercase hex characters). Bind loopback on an allocated
port; stdout reports SF366_LISTENING and port only. No Node or GUI required.
Use only the retained local canonical store/case, no original configuration
or historical evidence arguments. Fictional testing uses --fictional-study-id
instead of store/case; authentic rows are denied in fictional mode.
No browser or hosted service receives database credentials. Atlas connection
topology and authentic integration require separate acceptance under #335.

The service binds one explicitly registered study per process. Discovery
returns a one-element list, not arbitrary database browsing. The operator
assigns a stable opaque public alias (lowercase letters, digits, hyphens,
1–64 characters, starts with letter), **never reuse it for a different
study**. Raw study hashes, qualification/receipt identifiers and provenance
pins are private. Decision identity is the exact completed UTC decision end
within that study, ISO 8601 +00:00, on the five-minute grid. IS start exclusive,
IS end inclusive, exact split only BLOCKED/CENSORED; not chart-qualified.
Canonical path/profile pairs are returned in path/profile lexical order.
No inference of historical detail or original reads. Read-only queries validate
the whole persisted projection and current database qualification, with
canonical authority checks before and after authentic rendering. A request
uses a statement snapshot; invalidation denies subsequent requests, not
already delivered pixels. No cache; client clears affected data on denial
or disconnect and revalidates on use. No performance/large-study claim.

## Operations and wire shape

GET only, exact Host and bearer authentication, no Origin, request bodies or
cross-origin access. /v1/ready retains transport readiness; /v1/status
validates study availability. Standalone API does not serve /v1/view; the
existing viewer remains unchanged as a separate launch.

All successful responses have schema=sf-research-api-v1, data_mode FICTIONAL
or AUTHENTIC, execution_valid=false, certainty=SCENARIO_CONDITIONED, window=IS.
The following are the closed response fields in addition to that envelope:

| GET path | Additional fields |
| --- | --- |
| /v1/status | ready (true), chart (false), economics (false), max_page_size (100), sort (newest, oldest), cache_ttl_ms (0) |
| /v1/studies | studies: list of one study_id, is_start, is_end, unique_actionable, strategy_id and strategy_version (nullable for fictional), scenarios (path/profile pairs), metadata_availability |
| /v1/studies/{study_id}/inventory | study_id, inventory (existing sf335-research-inventory-v1 object) |
| /v1/studies/{study_id}/decisions | study_id, decisions (array), total, offset, limit, has_more, next_offset, continuation |
| /v1/studies/{study_id}/decisions/{decision_id} | study_id, decision, detailed_lifecycle, economics, chart |

Decision object: decision_id and decision_end_utc (same canonical timestamp),
scenarios (exactly four objects with path, profile, category, membership).
Categories BLOCKED, TARGET, STOP, EXPIRED, CENSORED, UNSUPPORTED; membership
BLOCKED iff category BLOCKED, otherwise CREATED. No detailed reason inferred.
Inventory reuses backend unique_actionable, lifecycle_candidates_not_chart_qualified,
exact_split_decisions and scenarios (path/profile, actionable, created,
completed_modeled, blocked/target/stop/expired/censored/unsupported counts).
Independent scenario denominators, not four distinct decision populations.
All counts are nonnegative integers. No new economic metrics or disagreement
diagnostics. Detailed lifecycle unavailable NOT_PERSISTED; economics withheld
NOT_APPROVED; chart unavailable UNSUPPORTED. Metadata not persisted is
UNAVAILABLE/NOT_PERSISTED; do not infer direction, label, instrument or prices.

List query parameters: search (substring of canonical decision timestamp,
digits/T/colon/plus/minus only, max 25), from/to inclusive UTC dates YYYY-MM-DD,
path/profile/category (all three required together), sort newest/oldest
(default newest), limit 1–100 (default 50), offset 0–100000 (default 0),
continuation (required for nonzero offset). URL encode plus in query values.
No duplicate or unknown parameters. A timestamp is unique within a study;
ordering therefore has no ties. All non-pagination query parameters must
remain identical on continuation. Token binds exact query, position and
IS-only projection to current process; restart or changed projection rejects
old tokens. Tokens are opaque and must not be persisted across sessions.
total counts matching common decisions, not outcomes; empty results are
success with total=0. next_offset and continuation null at end.

Errors: 400 INVALID_QUERY for malformed or unsupported query/continuation;
503 EVIDENCE_UNAVAILABLE for unknown identities, corrupt/stale/denied or
unavailable study, or service failure. Error envelope schema=sf-research-api-v1,
code only; transport-level fixed legacy errors for denied authentication,
unsupported methods and framing. No reflected inputs or internal diagnostics.
No fictional fallback. All responses no-store/private. Client must not
interpret denial as empty or zero. No chart retrieval in this version.

## Shared fictional example

The canonical selected-detail example is
[decision-v1.json](https://github.com/harishkamathuk/signalforge/blob/develop/tests/fixtures/sf366/decision-v1.json)
(path tests/fixtures/sf366/decision-v1.json; pin the accepted revision, not
develop, when consuming in Atlas). The authored S02 category pattern is not
a historical observation. Tests compare the actual application response with
this fixture. No raw prices or invented lifecycle events. Existing scientific
restrictions remain: G6 consumed, OOS SEALED, UNKNOWN != PASS,
T09b UNPROVEN_NOT_PASS, execution_valid=false.
