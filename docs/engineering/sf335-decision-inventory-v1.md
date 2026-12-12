# SF-335 B1 — private trading decision inventory (candidate V1)

Status: proposed extension of the accepted single-decision standing LOCAL
inspection contract. Synthetic development only until targeted 04 review,
appropriate owner scope reconciliation and normal FIN. No new protected study.

## Purpose and counting contract

Reuse the retained qualification and original accepted four-lane custody pins
from PR361. Validate current registration/qualification, then read exactly
the forty pinned saved-result/custody files through the existing reader and
complete four-lane causal admission. No candle file read or historical replay.
Do not derive a new oracle from an approximate timestamp join. The command
recovers the complete admitted partition of the exact common actionable oracle.

- Unique actionable = common decision ends, IS start < end <= split.
- Per scenario, actionable = created + blocked.
- Created = target + stop + expired + censored + unsupported.
- Completed modeled = contained STOP + TARGET; not observed executions.
- Terminal at or beyond split is censored before inspecting terminal reason.
  Never count eventual OOS exits, R or reason in IS populations.
- Expired means unfilled PRE_ENTRY_INVALIDATION or VALIDITY_WINDOW_END,
  with terminal bucket strictly before split.
- Other contained lifecycle states are unsupported, not losses.
- Lifecycle candidates = decisions before split with all four memberships
  blocked or supported contained lifecycle. This is a necessary screening
  condition, not actual chart eligibility. Per-decision context, field
  permissions and projection validation remain future work.
- Exact-split decisions are counted separately, not chart candidates.
- No pooled scenario totals, prices, R, event timestamps, raw rows, new
  economics or public release. Empty admitted populations produce zeros;
  admission failure produces no report.

## Local command (after review and approved merge only)

From the repository root in the existing isolated Python environment:

```sh
python -I -B scripts/sf335_inventory.py --store "$SF335_ARTIFACT_STORE" \
  --case existing-case --retained-config "$SF335_LOCAL_CONFIG" \
  --qualification "$SF335_RETAINED_QUALIFICATION"
```

Use the actual existing registered case name. The command checks canonical,
disjoint roots, the existing case and retained selection/qualification binding,
private store, finite resource/read bounds and revocation markers. It takes the
existing publication lock, rechecks current registration before publication,
and publishes an exclusive owner-only `inventory-CASE.json` in the private
store. Report includes private registration, selection, qualification and
creator-revision provenance. No overwrite, implicit retry or browser route.
An existing report is historical, not a continuously validated serving
interface: invalidation of its qualification invalidates its use. Future
catalog consumers must recheck registration/qualification and report integrity.
Do not share report, counts, paths or logs with hosted tools. Only coarse
success/denial status is returned. On failure preserve existing evidence and
private logs, investigate locally; do not delete records to force a retry.

## Proof and remaining gates

Handwritten fictional tests cover separate scenario populations, causal
blocking, empty, missing, duplicate, incorrect blocker, exact split,
unsupported and differing OOS continuation. These tests are counting-core
evidence, not proof of authentic CLI admission or full chart eligibility.
Require targeted 04 review of the new inventory output boundary, end-to-end
synthetic command testing, exact-head CI and eligible FIN before local use.
No changes to existing viewer, strategy, study or database schema.
G6 consumed; OOS sealed; T09b UNPROVEN_NOT_PASS; UNKNOWN != PASS;
execution_valid=false. No actual counts known until authorised local execution.
