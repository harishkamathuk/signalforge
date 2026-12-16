# Atlas third-party notices and asset provenance

This document identifies selected third-party components and records their applicable notices. It does not grant a licence to SignalForge or supersede any upstream licence. The dependency manifests and lockfiles remain the authoritative dependency inventory.

## Incorporated UI code

Atlas uses shadcn/ui components. The upstream MIT copyright and permission notice is retained in `licenses/shadcn-ui-LICENSE.txt` ([upstream licence](https://github.com/shadcn-ui/ui/blob/main/LICENSE.md), see note below). The historical component registry revision is not established. The licence was retrieved from the upstream main branch; the licence blob SHA `fad4d887a681dd49233e5ed01ee2c7a1513089a0` identifies the licence blob, not a repository commit.

For source redistribution, the available basis is the application's shadcn registry configuration (`components.json`), the shadcn-style component wrappers in `src/components/ui/`, and the retained upstream MIT notice. That notice expressly permits copying, modification, publication and distribution, provided its copyright and permission notice accompany copies or substantial portions. Retain the licence file with these sources. The project owner has confirmed ownership of application-specific code. Together these support a reasonable source redistribution basis; they do not establish an exact historical registry revision or comprehensive legal clearance.

The bounded incorporated-source review identified no specific additional copied material with unsupported redistribution permission. Component imports reference separately managed dependencies; this conclusion does not certify redistribution of dependency packages or compiled bundles, or select a licence for the application as a whole.

## Charting

TradingView Lightweight Charts 5.3.0 is supplied under Apache-2.0. The installed licence is retained in `licenses/lightweight-charts-LICENSE.txt`; the [version-pinned upstream notice](https://github.com/tradingview/lightweight-charts/blob/v5.3.0/NOTICE) is retained in `licenses/lightweight-charts-NOTICE.txt`.

TradingView Lightweight Charts™

Copyright (с) 2025 TradingView, Inc. https://www.tradingview.com/

The package README requires a user-visible attribution notice and link. The built-in chart attribution logo provides the link when visible. The library also incorporates portions of Microsoft tslib under BSD Zero Clause. Confirm the applicable licence and user-visible notice before distributing the application.

## Selected resolved dependencies

| Package | Version | Declared licence | Preserved package files |
|---|---|---|---|
| `lightweight-charts` | 5.3.0 | `Apache-2.0` | `lightweight-charts-LICENSE.txt` |
| `tslib` | 2.8.1 | `0BSD` | `tslib-CopyrightNotice.txt`, `tslib-LICENSE.txt` |
| `@lovable.dev/vite-tanstack-config` | 2.28.0 | `MIT` | Not found in package root |
| `lucide-react` | 0.575.0 | `ISC` | `lucide-react-LICENSE` |
| `caniuse-lite` | 1.0.30001806 | `CC-BY-4.0` | `caniuse-lite-LICENSE` |
| `lightningcss` | 1.33.0 | `MPL-2.0` | `lightningcss-LICENSE` |

The table is a targeted notice inventory, not a complete audit of transitive dependencies or distributed build artefacts. Preserve all applicable upstream licences and notices when redistributing packages, compiled browser bundles or other third-party material. Review any additional distribution obligations before release.

## Original application favicon

`public/favicon.ico` is derived from original SignalForge Atlas artwork generated with ChatGPT on 14 December 2026 and selected by the project owner. It replaces the prior favicon of uncertain provenance. The ICO contains 16, 32, 48, 64, 128 and 256 pixel variants.

SHA-256: `6ef826967271346fdf048491c1d9ff06dd3708de70705bc6b2d9d03dba6ea98b`.

The PNG master is retained separately. No assertion of exclusive intellectual property rights is made.
