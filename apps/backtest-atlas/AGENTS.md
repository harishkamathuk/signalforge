# SignalForge Backtest Atlas — Engineering Instructions

## 1. Authority and Scope

These application-specific instructions supplement the
SignalForge repository-level engineering instructions,
approved specifications and Definition of Done.

Atlas is located at `apps/backtest-atlas/` and retains
independent dependencies, build, test and runtime
configuration.

The existing Backtest Explorer remains a separate application
at `apps/backtest-explorer/`.

Repository consolidation does not authorise backend integration,
functional expansion or retirement of the existing application.

## 2. Engineering Rules

- Preserve published Git history. Do not force-push or
  rewrite published commits.
- Do not manually edit automatically generated files.
- Do not store credentials, secrets or private research data
  in the repository.
- Preserve committed dependency lockfiles and supply-chain
  controls.
- Do not introduce unnecessary dependencies or speculative
  infrastructure.
- Prefer simple, modular and maintainable implementation.
- Preserve existing application behaviour unless a change
  is explicitly authorised.
- Follow the repository Definition of Done and independent
  review requirements.

## 3. Application and Scientific Boundaries

- All application data must remain fictional, deterministic
  and local until authentic integration is separately
  authorised.
- Preserve the existing fixture and provider implementations
  in `src/signalforge/` and `src/research/`.
- Do not introduce backend connections, cloud services,
  authentication or external API requests without approval.
- Unspecified values use `Maybe<T>` with
  `{kind:"unavailable"}` and are rendered as text, never zero.
- Preserve distinctions between missing, withheld,
  unavailable and invalid data.
- Repeated fictional templates must not be represented as
  independent research observations.
- Do not invent aggregate performance metrics, historical
  metadata, execution outcomes or scientific evidence.
- Do not change approved strategy, execution or scenario
  semantics without explicit authorisation.
- The backend remains the authoritative source of scientific
  calculations when integration is subsequently authorised.

## 4. Application Architecture

- Case/profile/path selection lives in the `/` route URL
  search parameters, parsed by `parseSelection`.
- Preserve canonical decision selection and navigation
  behaviour, including legacy URL compatibility.
- Charting uses lightweight-charts, imported dynamically
  inside an effect because it is browser-only.
- Preserve chart lifecycle, failure recovery and cleanup
  behaviour.
- Components in `src/components/explorer/` remain free
  of embedded data.
- Preserve separation between presentation, fixture data,
  provider contracts and selection logic.
- Build before type-checking to regenerate the TanStack
  file-route tree.
- Do not manually modify `src/routeTree.gen.ts`.

## 5. Dependencies and Toolchain

Use the established application toolchain:

- Node.js 22.23.5
- Bun 1.4.5
- Playwright 1.56.1
- Wrangler 4.173.1 (current committed isolated browser-runner lock)

Install application dependencies using:

    bun install --frozen-lockfile

Preserve the independent browser-test dependency manifest
and npm lockfile in `tests/browser/`.

Dependency upgrades, build-system replacements and
vendor-specific dependency removal must be justified,
scoped and independently tested.

## 6. Linting

The `lint` script runs Oxlint with the rules in
`oxlint.config.ts`.

Run it after changing code and fix each finding in the
code. Do not disable a rule, add an ignore or add a cast
to bypass a finding. Fix type errors first.

Common findings:

- Unhandled promise: `await` it, return it or give it
  a `.catch()`. Use `void` only when a failure needs
  no handling.
- `as` cast: check the value instead.
- `sort()` or `reverse()`: use `toSorted()` or `toReversed()`.
- Impure render: read the clock, random values and refs
  in an effect or a handler.
- Component defined inside a component: move it to
  module level.
- File over 600 lines: move a component, hook or helper
  into its own file.

## 7. Build and Verification

Run the applicable application checks from
`apps/backtest-atlas/`:

    bun install --frozen-lockfile
    bun run build
    bunx --no-install tsc --noEmit
    bun run lint
    bun run test

Preserve the existing regression coverage, including
the accepted baseline of:

- 28 unit tests.
- 14 production Chromium browser tests.

Additional tests should cover new or changed behaviour.
Do not remove or weaken existing assertions merely to
obtain a passing result.

Production browser verification uses the generated Nitro
Cloudflare worker with isolated Wrangler and Playwright.

Use local-only execution, loopback binding and disabled
bundling. No Cloudflare deployment or credentials are
required.

The generic `vite preview` command is not suitable for
the existing Nitro worker output.

Verify representative navigation, chart rendering,
scenario selection, unavailable states, failure recovery
and supported responsive layouts.

## 8. Evidence and Acceptance

- Record the exact revision and relevant verification
  results before independent review.
- Distinguish application defects from environmental
  failures.
- Do not claim successful CI, deployment, acceptance
  or readiness without supporting evidence.
- Preserve reproducible provenance and applicable
  third-party copyright and licence notices.
- Keep private research evidence and operational
  diagnostics outside public repository history.
- Follow SignalForge's independent review, merge and
  post-merge verification requirements.

## 9. Execution and Deployment Restrictions

Local development and local production verification
do not constitute deployment authorisation.

Do not publish, deploy, connect authentic data sources,
introduce operational credentials or retire existing
applications without separately approved scope.

Repository consolidation must not weaken existing
scientific, confidentiality or engineering controls.
