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
  Synthetic integration and independent scientific review accepted; actual migration
  remains gated by local database readiness ([SF-365](https://github.com/harishkamathuk/signalforge/issues/365),
  [SF-369](https://github.com/harishkamathuk/signalforge/issues/369)).

- Standalone versioned loopback Research API for one registered IS study,
  with read-only categorical inventory, decision browsing and detail, and
  qualification-aware denial. Fictional engineering and Atlas wire-contract
  acceptance do not establish authentic deployment readiness
  ([SF-366](https://github.com/harishkamathuk/signalforge/issues/366)).

## Maintenance convention

For future material changes, add a concise entry to Unreleased in the same
pull request, using Added, Changed, Fixed, Security, Deprecated or Removed
as appropriate. Link the relevant issue or PR when useful. Explain the user
or maintainer impact, rather than listing every commit. Do not disclose
sensitive vulnerability details or private research evidence.

Only move entries to an explicitly established version and date as part of
an authorised release. Do not infer a release from a branch name, a merge or
the development package version. Historical releases are not reconstructed here.
