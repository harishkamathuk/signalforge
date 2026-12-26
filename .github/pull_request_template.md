## Work item

- Issue / work item:
- Applicable ADR(s) / normative specification:
- Branch:
- Strategy semantics changed: **No / Yes**
- Schema or migration changed: **No / Yes**

## Delivery relationship

Select exactly one relationship. Delete the two unused options and replace all placeholders
before submitting the PR. This is a human-readable declaration: ordinary references may
create cross-references, but this declaration does not itself create native
automatic-closing relationships and does not change Project Status, Priority/Workstream,
Issue Type, or Project membership.

- [ ] **A. Implements delivery Issue**
  - Delivery Issue: #NNN
- [ ] **B. Correction to existing PR**
  - Correction to PR: #NNN
  - Original delivery Issue: #NNN (or `None` if the corrected PR had no delivery Issue)
- [ ] **C. No delivery Issue**
  - Delivery Issue: None
  - Reason: [short explanation]

Rules:
- The delivery Issue is the Issue whose work this PR directly delivers.
- An Issue cited as parent, research or governance authority is not automatically the
  delivery Issue; keep such references under **Work item** or **Scope**.
- Correction PRs identify the original implementation PR and its confirmed delivery Issue
  when one exists.
- Do not use `Closes`, `Fixes`, `Resolves` or similar native closing keywords in this
  section.

## Scope

Describe what this PR implements.

### Explicit non-goals

State relevant work deliberately not included.

## Cross-cutting engineering review

- [ ] Applicable ADRs, strategy specifications and engineering standards were read.
- [ ] No unapproved strategy-semantic change was introduced.
- [ ] Strategy/shared-runtime ownership boundaries remain correct.
- [ ] Domain and persistence invariants remain aligned.
- [ ] Lifecycle/state-transition ordering was reviewed.
- [ ] Restart/recovery and idempotency implications were reviewed where applicable.
- [ ] Session/execution safety implications were reviewed where applicable.
- [ ] Public Python APIs have required Google-style docstrings.
- [ ] Mandatory rationale comments were added for non-obvious invariants/orderings.
- [ ] Generated API documentation was updated where applicable.
- [ ] Scope does not pull later milestone work forward without an accepted reason.
- [ ] Human and automated/third-party review threads (including Devin where present) were independently assessed.
- [ ] Actionable review findings have an evidence-backed reply and regression coverage where appropriate.
- [ ] No material review thread remains unresolved.
- [ ] Final required CI/validation is green after the latest review-driven change.

If an item is not applicable, explain why below rather than silently ignoring it.

## Strategy-abstraction proof

Reusable strategy-facing abstraction introduced/materially changed: **No / Yes**

If **Yes**:

- Strategy shape 1:
- Strategy shape 2:
- Strategy shape 3:
- Shared contract exercised:
- Hidden strategy assumptions challenged:

If fewer than three materially different shapes are used, explain why three are impracticable
and record the residual coupling risk. Do not add a speculative production strategy merely to
satisfy the count.

## Boundary & determinism review

Applicable: **No / Yes**

Complete this section when the change introduces or materially changes a serialization,
configuration, persistence, market-data, broker/API, identity/hash, timestamp/timezone, numeric,
or filesystem/data-source boundary.

For applicable boundaries, consider where relevant:

- [ ] precision loss
- [ ] canonicalization
- [ ] round-trip fidelity
- [ ] deterministic ordering
- [ ] timezone normalization
- [ ] duplicate / ambiguous values
- [ ] large / small magnitude boundaries
- [ ] invalid-but-parseable inputs
- [ ] identity collisions
- [ ] ambient/global-context sensitivity

Ask explicitly: **What information can be lost, changed, collapsed, reordered or interpreted
differently as data crosses this boundary?**

Evidence / focused invariant tests:

If no new or materially changed boundary exists, state that explicitly rather than manufacturing
irrelevant checks.

## Adversarial review findings

Record every material finding discovered during implementation or review.

For each finding:

**Finding:**

**Risk:**

**Correction:**

**Evidence / test:**

**Permanent record:** ADR / PR / source comment+test / strategy specification / not applicable

If none:

`No material adversarial findings.`

## Documentation impact

Describe:

- public API/docstring changes;
- rationale comments added;
- MkDocs/mkdocstrings pages added or changed;
- ADR/engineering-standard changes.

If none, explain why documentation is unaffected.

## Persistence / recovery impact

Describe any durable-state, migration, recovery, idempotency or restart implications.

If none:

`No persistence/recovery impact.`

## Validation

- [ ] Focused tests passed
- [ ] Full pytest suite passed
- [ ] Ruff passed
- [ ] strict mypy passed
- [ ] `mkdocs build --strict` passed
- [ ] `git diff --check` passed
- [ ] Alembic checks passed where applicable
- [ ] Replay/golden tests passed where applicable

Evidence / counts:

## Project Flow delivery-gate record

See [Project Flow policy](../docs/engineering-definition-of-done.md#project-flow--ci-review-and-conditional-fin-policy). Complete this section for FIN; use `Not delegated` when appropriate.

- PR head SHA / target branch and base SHA / intended merge method:
- Prospective integration tree SHA and how equivalence was verified:
- Required PR checks: workflow, event, run ID, attempt, checkout SHA/ref, tested tree SHA, outcome:
- Independent REV: reviewer, exact revision/tree, decision, outstanding findings:
- Per-PR conditional FIN authority: owner decision, operator, binding exact revisions/conditions; or **Not delegated**:
- After merge: actual merge SHA / target / required push CI run IDs and attempts / tested tree and outcomes:
- Pending state: `MERGED — POST-MERGE VERIFICATION PENDING` or **verified complete** (with proof):
- Accountable monitoring/resumption owner, escalation route, and dependent work held:
- Owner-waiting evidence (natural cycle only): PR CI duration, REV overlap, critical path, owner-blocked intervals, push CI duration; explicitly separate observed from projected and avoid double-counting:

## Completion statement

Confirm either:

`Acceptance criteria satisfied; no unresolved architectural or strategy blocker.`

or describe the remaining blocker explicitly.
