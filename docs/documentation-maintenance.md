# Documentation maintenance

The owner of a behaviour-changing PR identifies the affected documentation,
updates it with the change, and records the supporting evidence. Workstream 07
coordinates audience navigation, documentation quality and independent review.
Follow the [Engineering Definition of Done](engineering-definition-of-done.md)
for delivery and review.

## Update the affected guides

- Start from the accepted strategy specification, architecture decision record
  (ADR), and tested implementation. Keep the canonical paths stable.
- Update the capability status, limitations and relevant user or operator
  journey when behaviour or authority changes. Use generated API pages to
  describe public interfaces and link them to the canonical contract.
- Record a reproducible finding in the PR or a linked issue if it outlives
  the change. Include the affected page, evidence revision and limitation.

## Record build and claim provenance

The **package version** is defined by `pyproject.toml` and is currently `0.0.0`
in the development preview. The **build revision** is the exact Git commit
used for the generated site. The **capability evidence revision** is the
revision, accepted PR or test that supports an individual claim. Preserve
pinned historical evidence while it still applies.

In a clean checkout, activate the environment from the
[Contributor Guide](contributor-guide.md) and run:

```bash
git rev-parse HEAD
git status --porcelain
python --version
python -m pip list --format=freeze
mkdocs --version
export SOURCE_DATE_EPOCH="$(git log -1 --format=%ct)"
mkdocs build --strict --clean --site-dir site
python scripts/check_docs_links.py --site site
python -m pytest -q tests/unit/test_docs_links.py
```

Record the command outputs, exit codes, revision, package versions and generated
file inventory with the review. For a publication candidate, use the same
source revision and reviewed dependency versions and include a sorted file
list and SHA-256 manifest for the built files. Store this evidence outside the
generated site until its disclosure has been reviewed.

The link check reads built HTML without contacting external services. It checks
local page and asset destinations, page fragments and the navigation links
emitted by MkDocs. Repository `blob/develop` URLs to root Markdown documents
are mapped to the candidate checkout. This lets a new root document be checked
before merge. GitHub renders root Markdown fragments. Check those in the
candidate when changing such a link. The validator verifies the mapped file's
presence. It skips unrelated external URLs, dynamic URLs and references inside
CSS and JavaScript. Focused tests create temporary broken links and verify
the failures. Validate changed external authorities separately when needed.

## Check material presentation changes

Preview locally with `mkdocs serve`. Check the changed journeys and one
representative generated API page at 320, 390 and 1440 CSS pixels as applicable.
Record the browser and viewport, console errors, scroll dimensions, contrast
states and screenshots. Use keyboard navigation and inspect accessible names
and expanded states for changed controls. Confirm expected search, code
copying and navigation with external requests blocked when changing assets.
Capture targeted observations without claiming site-wide accessibility
conformance.

## Prepare a publication decision

1. Build from the reviewed commit and capture the environment and static
   inventory, including generated API pages, embedded source, search index and
   bundled assets.
2. Review content and assets for credentials, protected market data, private
   results and operational records. Review bundled theme files, fonts,
   scripts and syntax highlighting with the owner of the
   [licensing and third-party rights decision](https://github.com/harishkamathuk/signalforge/issues/356).
   Preserve existing upstream attribution and document any publication
   obligations. SignalForge currently has no explicit project licence.
3. Propose GitHub Pages as a future host. If approved, prefer a GitHub Actions
   artifact from the exact reviewed revision, with deployment restricted to an
   approved environment. A branch-backed Pages source is another option if
   the owner accepts the extra branch and rollback workflow. Record and verify
   the actual Pages configuration before selecting a method.
4. Obtain explicit owner approval for publication, the chosen settings and the
   intended URL. Review the site and manifest before uploading an artifact for
   deployment. This repository's current Pages configuration remains
   unverified. Readiness checks use local serving.
5. For an approved deployment, retain the previous known-good revision and
   manifest. If the new site fails validation, redeploy the previous reviewed
   build and verify important routes. If disclosure or rights concerns require
   withdrawal, have the authorised owner disable publication and remove
   affected artifacts or domains as applicable. Verify that the published URL
   stops serving the site and track any cached copies separately.
