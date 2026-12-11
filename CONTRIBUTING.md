# Contributing to SignalForge

SignalForge is a developer-preview trading research framework. Public visibility
does not establish an open-source licence, unrestricted reuse rights, a stable
release, or a commitment to accept or support external contributions. No
explicit project licence is currently declared. Discuss intended contributions
and permission questions with the owner before starting work.

## Choose and agree the work

Start with the [issue tracker](https://github.com/harishkamathuk/signalforge/issues).
Confirm the issue's scope, acceptance criteria and current owner decisions.
Do not treat an open backlog item as implementation authority. Obtain approval
for material changes to strategy rules, capital exposure, execution correctness,
durable state, recovery, auditability or destructive/high-impact API or schema
contracts. Routine engineering choices within approved scope do not require
repeated approvals.

Read the [contributor guide](docs/contributor-guide.md) for development setup,
focused validation, database safety and a reference-strategy walkthrough.
The [engineering Definition of Done](docs/engineering-definition-of-done.md),
[Python documentation standard](docs/python-documentation-standard.md) and
applicable ADRs and versioned strategy rules govern the work.

## Prepare a contribution

- Work on a focused feature branch from the agreed `develop` revision.
  The integration branch is `develop`; `main` is reserved for stable/released
  code by convention. Release and hotfix branches have their respective roles.
- Preserve deterministic completed-candle behavior, accepted strategy rules and
  the separation of strategy policy from lifecycle, persistence and adapters.
- Add tests for changed contracts and meaningful failure cases. Update relevant
  documentation in the same change, including generated API reference when
  applicable. Follow the [changelog convention](CHANGELOG.md) for material changes.
- Run focused checks and applicable repository gates. Record exact revisions,
  commands, outcomes, skips, limitations and sanitized evidence.

## Pull requests

Target `develop` for normal implementation and documentation PRs. Reference
the issue, approved scope, relevant contracts, changed files, validation and
unresolved findings. State whether strategy, API, schema, persistence or recovery
behavior changed. Obtain appropriate adversarial and specialist review; a green
CI run alone is insufficient. Address material findings and retain dispositions
in the PR. Use the normal merge-commit method only after the applicable gates
and owner authority are satisfied. Do not close partial work as complete.

## Confidentiality and security

Do not commit credentials, secret environment files, account configurations,
protected market data, private research results, database contents or raw
operational logs. Use small deterministic public fixtures. Ignore rules are not
a confidentiality boundary. Never run destructive migration tests against a
development or operational database.

Do not disclose sensitive vulnerability details publicly. A verified private
security-reporting route is not yet documented; do not assume a particular
reporting channel or support commitment. General non-sensitive engineering
questions can use the issue tracker. See the contributor guide for evidence
handling.
