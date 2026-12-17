# Changelog

## Unreleased

This section records material changes to the development branch before a
release is explicitly established. It is not a release announcement. The
current package version and branch conventions are described in the
[README](README.md).

### Added

- Contributor entry point and development guide, including focused validation,
  reference-strategy orientation and database safety boundaries.

- Authenticated local IS research inventory importer with categorical PostgreSQL
  persistence, qualification-bound access and explicit publication reconciliation.
  Synthetic integration and independent scientific review accepted; initial authentic
  owner-local import and reconciliation succeeded
  ([owner-reported evidence](https://github.com/harishkamathuk/signalforge/issues/365#issuecomment-7662054593)).
  SF-365 is closed; direct independent host verification and broader authentic
  rebuild/restore readiness are not established. Remaining
  [SF-369 operations](https://github.com/harishkamathuk/signalforge/issues/369)
  and SF-366 LOCAL API integration are separate gates.

- Standalone versioned loopback Research API for one registered IS study,
  with read-only categorical inventory, decision browsing and detail, and
  qualification-aware denial. Fictional engineering and Atlas wire-contract
  acceptance do not establish authentic deployment readiness
  ([SF-366](https://github.com/harishkamathuk/signalforge/issues/366)).

- Accepted standing LOCAL single-decision IS inspection and ordinary restart
  using registered saved inspection data; owner-reported authentic chart and
  restart evidence ([SF-335 FIN](https://github.com/harishkamathuk/signalforge/issues/335#issuecomment-7651191979)).
  No new historical execution or general trader availability.
- Accepted PostgreSQL categorical research persistence foundation
  ([SF-364](https://github.com/harishkamathuk/signalforge/issues/364), migration 0011).

### Changed

- Audience-oriented documentation navigation, targeted accessibility fixes and
  repeatable strict build/link validation ([SF-342](https://github.com/harishkamathuk/signalforge/issues/342));
  publication remains separately gated.

## Maintenance convention

For future material changes, add a concise entry to Unreleased in the same
pull request, using Added, Changed, Fixed, Security, Deprecated or Removed
as appropriate. Link the relevant issue or PR when useful. Explain the user
or maintainer impact, rather than listing every commit. Do not disclose
sensitive vulnerability details or private research evidence.

Only move entries to an explicitly established version and date as part of
an authorised release. Do not infer a release from a branch name, a merge or
the development package version. Historical releases are not reconstructed here.
