# SignalForge Backtest Atlas

Atlas is the research workstation frontend within the
SignalForge monorepo, located at `apps/backtest-atlas/`.

The application uses React, TypeScript, Vite and Tailwind,
with deterministic fictional research fixtures.

Atlas retains its independent fixture mode. SF-335 Checkpoint A adds an
explicit connected-fictional categorical mode through the existing SF-366
Research API. Checkpoint B adds bounded saved-chart presentation.
Authentic integration remains subject to separate local qualification and approval.

The application was originally developed with
[Lovable](https://lovable.dev).

## Repository architecture

Atlas retains its own dependencies, lockfiles, build,
testing and runtime configuration.

The existing Backtest Explorer remains a separate
application at `apps/backtest-explorer/`.

Backend integration is governed by SF-335. Legacy application retirement
remains a separately authorised work item.

## Development

Use Node.js 22.23.5 and Bun 1.4.5, matching the initial successful locked install and build in Atlas CI. Keep the committed lockfile and supply-chain settings unchanged.

```sh
bun install --frozen-lockfile
bun run build
bunx --no-install tsc --noEmit
bun run lint
bun run test
bun run dev
```

Open the local URL printed by Vite. Check decision search/filter/sort, previous/next, all four scenarios, legacy URLs such as `/?case=S01&profile=ADVERSE&path=OLHC`, the unavailable local study, empty results, chart controls and desktop/mobile layouts. No historical research data or credentials are needed. All five workstation pages are available in the fictional local workspace. Record exact commit and command outputs before independent review.

### Browser verification

Atlas CI runs the isolated Playwright 1.56.1 Chromium suite in `tests/browser` against the generated Nitro Cloudflare worker after the production build, using isolated Wrangler 4.173.1 (current committed browser-runner lock) in local-only mode with bundling disabled. The application dependency manifest and lockfile are unchanged. Screenshots, HTML report and failure traces are retained in the `atlas-browser-evidence` Actions artifact for 14 days. This is real browser evidence, not a deployed Lovable test.

Selection policy: retain the requested visible decision; otherwise use the first result in the current sort order; empty results remove the decision parameter. Legacy case links are canonicalized to decision IDs. Inventory filtering and chart inspection scenarios are independent. The 24 records are synthetic repetitions of three authored templates, not research observations.

The generic `vite preview` command is incompatible with the generated Nitro worker output (missing `dist/server/server.js`). Browser CI instead invokes Wrangler with `.output/server/wrangler.json`, `--local --no-bundle`, and loopback binding. No deployment or Cloudflare credentials are required. The isolated runner uses its committed npm manifest and package-lock.json with npm ci --ignore-scripts; direct versions remain unchanged. The lock was generated with Node 22.23.5/npm 10.9.9. Playwright installs the pinned Chromium distribution separately; OS packages and runner images are not locked by npm. Chart fault tests exercise initialization, runtime resize/crosshair exceptions, retry and stale callback cleanup at the library boundary.

### Overview and study browsing

The `/overview` and `/studies` pages share the existing study query and workstation shell. Study selection remains in URL search parameters across navigation; `/` remains the decision-browser entry. Ready fictional studies display fixture metadata and provenance; unavailable authentic studies show unavailable fields rather than zero or substituted fixtures. Aggregate performance metrics remain unavailable. Build before type-checking to regenerate the TanStack file-route tree using the existing Vite plugin. No generated files are edited manually.

### Scenario analysis and diagnostics

The `/scenario-analysis` page compares scenario-specific lifecycle and outcome counts, explicitly labels outcome-reason disagreement, and links individual fixture records to Trading Decisions. Repeated templates are not independent observations. Aggregate performance values remain unavailable. The `/diagnostics` page exposes existing provider-wide availability and separate selected-study readiness. Missing, withheld and unavailable values retain their reasons. The fixture pages do not consume connected data. No authentic data, external requests, or new execution semantics are introduced.


### SF-335 Checkpoint A — connected fictional research

Scope: [owner approval](https://github.com/harishkamathuk/signalforge/issues/335#issuecomment-7751386695),
[independent REC acceptance](https://github.com/harishkamathuk/signalforge/issues/335#issuecomment-7751689328)
and [accepted SF366 wire contract](https://github.com/harishkamathuk/signalforge/pull/375#issuecomment-7673663138).
Checkpoint A covers v1 categorical evidence. The v2 chart extension is described below.

- Fixture mode is unchanged at `/`; select **Connected fictional research** or
  open `/?mode=connected-fictional`. Connected mode uses one explicit study per
  API process. The first discovered alias is locked for the session.
- Select a common decision explicitly. Exact deep links use `study` and
  `decision` query parameters, URL-encoding the literal `+00:00` suffix.
  Connected selections and continuation tokens remain in memory, not persistent
  browser storage. Explicit decisions require a study alias; decision-only
  links deny before any connected reads. Unselected study discovery remains
  available. Unknown explicit identities deny instead of defaulting.
- Only timestamp search, UTC date ranges, lane/category filters, newest/oldest,
  bounded pages and first/next pagination are supported. A stale continuation
  clears and restarts the first page once. Inventory is study-wide; page totals
  count common matching decisions, not scenario rows.
- The existing API's closed schema and exact canonical lane keys are validated
  on the server and again by the consumer. The committed detail example is pinned
  to PR375 HEAD `015f0c651e7818d4f05484d9a10c67b3eea3722a`, blob
  `3feb0c66596478c5b345f709b6b3b47b45a17fb3`. In v1, chart and detailed lifecycle
  remain unavailable and economics remain withheld.
- Transport readiness is not evidence readiness. The connected view uses no
  fixture query cache; each selection/filter/page/revalidation calls the API.
  A 15-second active-browser lease starts at request initiation; revalidation
  starts at 10 seconds from initiation (immediately after slower successful
  reads), on focus and on reconnect. During automatic same-selection renewal,
  already validated evidence remains visible only within its original lease.
  A successfully validated replacement is installed atomically; an unchanged
  chart retains its interaction state. Explicit revalidation, focus, selection
  changes, expiry, denial, hide and disconnect clear affected data. An
  unattended browser invalidation probe and controlled-clock tests exercise
  refresh, expiry, timeout and obsolete responses. Previously delivered pixels and
  suspended browser memory cannot be retroactively revoked. Multi-request views
  are not a database transaction; each API call validates its own snapshot.

The production Atlas worker mediates only allowlisted GET operations at
`http://127.0.0.1:4173/api/research/`. A local runtime must supply server-only
`SF335_CONNECTED_MODE=fictional`, `SF335_CONNECTED_API_ORIGIN` (exact loopback
HTTP origin) and `SF335_CONNECTED_API_TOKEN` (64 lowercase hex). Use a private
local Wrangler `.dev.vars` beside the generated server configuration or an
equivalent server binding. Nitro v3 attaches the Worker bindings to the request
runtime; the custom SSR entry must not assume the native Worker fetch signature. Do not put credentials in URLs, VITE variables,
source, CLI arguments, browser storage or logs. No CORS relaxation, arbitrary
upstream routing or external deployment. Redirect responses are denied without
following the destination. Non-root fixture pages reject explicit connected or
unknown modes instead of substituting fixtures. The Research API uses its own
restricted reader and remains independently runnable.

**Reproducible fictional verification:** the existing Atlas CI builds the
production worker and runs its fixture Chromium suite, then provisions a
fresh disposable PostgreSQL 16 service using the existing migration chain,
database marker and test guard. The guarded
`python -m scripts.sf335_atlas_fictional_probe run --runner <isolated-runner>`
command (from repository root) requires the same disposable database and
environment as the Atlas CI step. It imports three fictional common decisions,
creates a dedicated read-only test role, starts the real SF366 entry, verifies its direct readiness, supplies
private temporary worker bindings, exercises the built browser path, and
restarts/invalidate-tests the fictional service. It removes only its own
temporary bindings and test records. The existing isolated runner must have
its committed npm dependencies and Chromium installed, with ATLAS_ROOT and
ATLAS_WRANGLER configured. Never run against an authentic or operational
database. No new deployment or protected research authority follows.

This is engineering evidence only; no chart qualification, performance,
scientific or authentic cutover claim. G6 consumed; OOS SEALED; UNKNOWN != PASS;
T09b UNPROVEN_NOT_PASS; execution_valid=false.

### SF367 Checkpoint B — saved decision charts

The [minimum chart contract](../../docs/engineering/sf367-minimum-chart-v1.md)
governs the two v2 reads alongside v1. In connected fictional mode, select a
decision to inspect its saved minute candles and switch among four modeled
lanes. The crosshair preserves exact OHLC text and reports volume only in its
declared units. Dashed levels and event labels are scenario-conditioned.
No observed execution or gross modeled R is disclosed. Blocked lanes have no R.

A capability response does not guarantee a chart. Missing eligible charts show
NOT_PERSISTED. Exact-split, censored and unsupported cases show UNSUPPORTED.
Inconsistent identity, categories, availability or malformed evidence clear
the entire selection. If exact prices collapse at rendering precision, the
chart is unavailable. Selection and refresh share the active workspace lease
and cancellation boundary. The categorical API's own disclosures remain separate.

The authentic-mode shell accepts only the configured browser origin at the root
with `?mode=connected-authentic`, matching server-only
`SF335_CONNECTED_MODE=authentic`, fixed `SF335_CONNECTED_STUDY_ALIAS`, and the
restricted loopback API bindings above. The URL alone grants no access.

### SF-369 — owner-private production access

[Owner decision](https://github.com/harishkamathuk/signalforge/issues/369#issuecomment-7833632891)
permits an ordinary owner-controlled browser via Tailscale Serve HTTPS to the
local production worker. Keep Wrangler bound to `127.0.0.1:4173`, and SF366 and
PostgreSQL loopback-only. Set the **server-only** binding
`SF335_CONNECTED_BROWSER_ORIGIN=https://example.example-tailnet.ts.net`,
replacing the invented hostname with the exact private gateway origin (no
trailing slash). Omission preserves loopback browser access for existing
fictional and synthetic tests. This binding does not set the API origin or
establish access control. The API origin remains exact loopback HTTP.

Use the gateway's owner-only access policy; membership of the tailnet alone
is insufficient. No Funnel, LAN/public listener, direct remote API/DB/Atlas
listener, hosted deployment or browser. See [Tailscale Serve documentation](https://tailscale.com/docs/reference/tailscale-cli/serve).
Verify the actual proxy preserves the configured Host and exact HTTPS
origin (or same-host HTTP transport with `X-Forwarded-Proto: https`).
Conflicting Origin/Host/forwarded host, scheme or port are denied; forwarding
metadata is not an authentication mechanism. Never route by client-supplied
forwarded headers. The pinned Wrangler HTTP worker adapter rewrites same-host
URL-valued headers to its internal HTTP scheme; an explicit Origin rewritten
this way is denied rather than treated as HTTPS. Atlas uses ordinary
same-origin GETs without an Origin header. Do not weaken Origin validation or
switch transport normalization to admit a downgraded Origin. Verify the
actual owner-browser path before connecting private evidence. No dedicated isolated browser, blanket outbound/DNS/proxy
denial or local display infrastructure is required; bundled assets,
same-origin CSP, no-store/no-referrer and no external application evidence
traffic remain mandatory.

Before authentic operation, finish amendment REV/FIN and prove owner access,
non-owner denial, loopback listeners, no public/LAN exposure and no external
application evidence transmission with harmless nonprivate requests. Then
follow the [SF367 contract](../../docs/engineering/sf367-minimum-chart-v1.md)
for the already conditionally authorised single registered publication and
owner acceptance. No private credentials, evidence or diagnostics in hosted
tools, no historical rerun.

The production-worker gateway transport regression uses an invented host
and synthetic upstream only:
`node node_modules/@playwright/test/cli.js test --config private-origin.config.mjs`.
This is not proof of actual Tailscale access or authentic readiness.

In the isolated browser runner, run `node node_modules/@playwright/test/cli.js test --config chart.config.mjs`
after the normal production suite. The locked worker uses inert test bindings
and Playwright intercepts API reads with invented packets. This checks shell
privacy, chart behavior and denial independently of the separate B4 integrated
PostgreSQL and standalone API proof.

**Actual fictional chart proof:** after building and preparing the existing isolated
runner, use the same guarded disposable PostgreSQL environment as the Checkpoint A
probe. From the repository root run:

```sh
python -m scripts.sf335_atlas_fictional_probe chart --runner <isolated-runner>
```

This separate B4 probe commits the shared SF367 chart fixture and matching four
categorical lanes, checks committed readback, then exercises the real standalone
Research API, restricted reader and production Chromium path. It checks exact
mediated chart values, all modeled lanes, missing/unsupported masks, corruption
and recovery, obsolete response suppression, disconnect, restart and automatic
invalidation. It retains a fictional chart screenshot in the isolated runner
(`sf367-fictional-chart.png`) and cleans up its own rows, role and temporary
bindings. Successful execution is fictional engineering proof, not authentic
qualification or owner acceptance. Never use an operational or authentic DB.


### SF391 temporary owner-private LOCAL timing exception

The [owner-approved exception](https://github.com/harishkamathuk/signalforge/issues/391#issuecomment-7846874608) is enabled **only** by adding `SF335_LOCAL_TIMING_EXCEPTION=owner-private-v1` to the existing mode-600 server-only `.output/server/.dev.vars` for the authenticated owner-private LOCAL deployment. Build the local worker first, then restore the existing private `.dev.vars`, add the flag and restart Wrangler. A fresh build can replace generated output, so reapply the private binding after every rebuild. Never expose the Research API token or place this flag in `VITE_*`, browser URL, or storage. A fixed non-secret marker in the authenticated SSR shell selects the local timing profile. It does not confer access rights.

The opt-in profile sets a **120s complete retrieval deadline**, **60min** automatic renewal and **65min request-start** evidence expiry, and extends the local worker's per-upstream timeout from 20s to 120s. Non-opted-in connected sessions retain 15s/10s/15s browser deadlines and 20s upstream timeout; fictional sessions reject this exception. All observed failures, denials, selection changes, manual refresh and focus/hide/offline/reconnect clear the affected evidence as before; never extend a pending old lease.

Historical research is not a live market feed. The temporary longer validity window avoids expensive repeated full retrieval and chart disruption while SF367 eligible chart coverage is expanded; it increases exposure to otherwise undetected qualification revocation and is **not** a permanent policy. Roll back by removing the flag, rebuilding/restarting the local worker as required, and verifying ordinary timing returns. See the [versioned chart contract](../../docs/engineering/sf367-minimum-chart-v1.md) and deferred [SF393 review](https://github.com/harishkamathuk/signalforge/issues/393). Adoption requires targeted 04.65 REV/FIN; this flag grants no bulk publication, protected execution or external release.

### Strategy-timeframe (5m) and execution (1m) chart behaviour (SF-450 / SF-485)

- For D2-qualified `btc_momentum_baseline_v0` (`0.1.0-experimental`) studies, the default **5m Strategy** view derives every complete canonical 5-minute candle wholly contained within the admitted 1m chart context (`PRE_SIGNAL`, `SIGNAL`, and `POST_DECISION` phases) using exact BigInt decimal OHLC comparisons and safe-integer BigInt volume aggregation.
- Incomplete leading or trailing 1–4m edge fragments are omitted (never promoted to completed 5m candles) and explicitly disclosed with exact UTC interval bounds, admitted minute count, and guidance to switch to **1m Execution**.
- Lifecycle events (`Signal`, `ARMED`, `Entry`, `Exit`, `Expired`, `Invalidated`) are annotated on their containing **completed** 5m bar with exact saved 1m UTC timestamps in the label; events falling inside an omitted incomplete interval are surfaced in a dedicated **Omitted-interval lifecycle events** callout rather than snapped backward onto an earlier candle.
- **Cross-mode viewport preservation (bounded C2 behaviour):** When toggling `5m Strategy ↔ 1m Execution` within the same study and decision, Atlas captures the current visible UTC time range (`getVisibleRange()`), clamps it to the target series' representable `[firstBar, lastBar]` UTC bounds, and restores it via `setVisibleRange()` where representable (`data.length >= 2` and `clampedFrom < clampedTo`). Single-bar 5m series, non-overlapping ranges, failed/null range captures, `Reset chart` / `Fit all candles`, and study or decision changes clear the saved range and fall back cleanly to `fitContent()`. Crosshair positions are not pixel-identical across resolutions; unchanged-mode/unchanged-data automatic renewals preserve canvas identity, viewport, and crosshair continuity without remounting.
