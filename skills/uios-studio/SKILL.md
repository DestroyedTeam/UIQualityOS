---
name: uios-studio
description: Assemble cohesive, domain-fit UI/UX directions with modern 2026 open-source libraries, complete symmetric icon and CJK font asset plans, calibrated visual effects/materials/micro-craft, inline visual previews, and automatic UIOS usage telemetry feedback. Use for Express Studio design delivery or to elevate Standard/Deep visual and interaction craft.
---

# UI Quality OS Creative Studio & Craft Assembler

Use `$uios-studio` to turn abstract product requirements into genuinely attractive, ergonomic, modern software interfaces—grounded in UIOS's expanded style taxonomy, 2026 open-source ecosystem catalog, curated asset/icon/font catalog, visual effects & micro-craft catalog, and local consolidated project vault.

Read `../../references/ecosystem-and-assets.md`, `../../references/effects-and-craft.md`, and `../../references/telemetry-and-vault.md`.

## 1. Resolve Domain-Fit Starter Kit First

Before drafting any wireframe, HTML prototype, or UI code:

1. Query the unified starter-kit engine (via MCP `uios_recommend_kit` or CLI):
   ```bash
   python3 ../../scripts/catalog_query.py recommend \
     --product "<product job & audience>" \
     --target <target> [--target <target2>] \
     [--framework <framework>] \
     [--mood "<desired tone/domain>"] --json
   ```
2. Match the **domain aesthetic** instead of defaulting to conservative monochrome or warm templates:
   - AI developer/prosumer consoles, agent routers, migration harnesses → `neural-console` + `wizard-migration` / `master-detail-inspector`
   - macOS Tahoe / iOS 26 / Windows 11 native utilities & quick-recall shelves → `liquid-glass` + `quick-recall-shelf`
   - Computer-use companions, floating live HUDs, non-OS pointers → `ambient-hud` + `floating-hud-companion`
   - Game emulators, media libraries, controller-first shells → `player-arcade` + `media-library`
   - Expressive consumer / mobile / onboarding apps → `expressive-elastic`
   - Resumes, portfolios, bilingual printable reports → `editorial-print` + `document-print-canvas`
   - IM bot / Feishu / Slack / Discord control planes → `bot-card-control-plane`
3. Check the local consolidated vault (`catalog_query.py search --domain vault`) and historical experience (`uios_recall_experience` / `experience.py query`), always keeping them labeled `Historical Local Experience — NOT current research`.
4. If the user requests a style, effect, asset, or open-source framework not yet present in UIOS catalogs, immediately record a `catalog_miss` via `uios_log_usage` or `telemetry_harvester.py log-usage` so UIOS evolves proactively.

## 2. Mandatory Studio Craft Invariants (Learned from Real Cross-Project Failures)

Apply every invariant unless explicitly overridden by the user:

1. **Inline Visual Preview Before Asking for Direction Choice:**
   - Never ask a user in text or voice chat to pick "Direction A vs Direction B" from unseen file paths on disk.
   - Always deliver an inline rendered HTML preview (e.g., T3 Code `html_preview` -> `html_render`) or rendered PNG screenshots paired with concise structural differences (`why_fit` / `why_not`).
2. **100% Symmetric Visual Grammar & Complete Icon Coverage:**
   - Never mix icon cards on one side (e.g., Source) and a plain dropdown on the paired side (e.g., Target).
   - Never ship half-filled icon grids where some items have logos and others show blank placeholders. Pair `Simple Icons` + `Lucide`/`Phosphor`/`Tabler` with a deterministic geometric monogram tile fallback so 100% of entities share identical visual weight and container geometry.
   - Follow semantic icon rules: Settings MUST use a gear/sliders glyph—NEVER a 3-line hamburger/list icon.
3. **3-Mode System Appearance & High Contrast Parity:**
   - Default desktop and web apps to `System` (auto-following OS Light/Dark changes live) alongside explicit `Light` and `Dark` overrides and OS High Contrast (`forced-colors` / `SPI_GETHIGHCONTRAST`) adaptation.
   - Bind every toolbar, header, and modal icon strictly to semantic foreground tokens (`currentColor` / `onSurface`) so icons never turn black-on-dark.
4. **Control Micro-Craft & Native Window Chrome:**
   - Explicitly specify and style scrollbars (`ghost-rail-transient-scrollbar`), splitter handles (hover-reveal), dropdowns/comboboxes, checkboxes, radio buttons, focus rings, and greyed-out disabled states (downgrading BOTH icon and text plus exposing an inline reason).
   - On Windows, wire native DWM rounded corners (`DWMWA_WINDOW_CORNER_PREFERENCE`), immersive dark titlebar (`DWMWA_USE_IMMERSIVE_DARK_MODE`), and Mica/Acrylic backdrops when applicable.
   - On macOS, honor continuous squircle corners, native translucency (`NSVisualEffectView` / Liquid Glass), and non-intrusive floating HUD behavior.
5. **Calibrated Visual Effects & Fluid Motion:**
   - Use pointer-down immediate tactile acknowledgment (`scale(0.975)` or crisp highlight), interruptible velocity-aware springs (never sluggish `ease-in` on enter), subtle layered elevation shadows, and purposeful shared-element transitions (`layoutId` / View Transitions).
   - Provide explicit `prefers-reduced-motion` and `high_contrast` fallbacks for every effect.
6. **Guided End-to-End Flow & Inline Data Preview:**
   - Keep multi-step workflows (Select -> Preview -> Stage -> Apply -> Rollback) coherent on the primary workspace instead of hiding commit actions in unrelated tabs.
   - Show real inspected preview data (redacted safely) rather than empty metadata boxes.
7. **CJK & Cross-Platform Typography Integrity:**
   - Always pair Latin UI/mono stacks with explicit CJK fallbacks (`PingFang SC`, `Microsoft YaHei UI`, `Noto Sans CJK SC`) and declare CI font installation (`fonts-noto-cjk`) when running headless scaled-layout tests.
8. **Binding-Preservation Matrix for Existing-App Redesigns:**
   - When reorganizing an existing app's UI, inventory and lock every existing control binding, signal/callback, config key, and theme mode BEFORE moving controls so zero functionality silently drops.

## 3. Express Studio Route vs Formal Release-Gate Route

- **Express Studio Route** (for fast-moving internal tools, rapid desktop/web apps, and iterative redesigns where cryptographic attestation is not requested):
  - Deliver a clean, human-readable `.ui-os/DESIGN.md`, `.ui-os/tokens.dtcg.json`, interactive previewable HTML/component prototypes, starter-kit library/asset/effect choices, and a binding-preservation checklist (for redesigns), followed by live runtime/Playwright verification.
  - Label Express Studio runs truthfully as `studio_express_verified`—never claim formal cryptographic `release_eligible=true` from Express Studio.
- **Formal Release-Gate Route** (for Standard/Deep frozen fidelity contracts):
  - Feed `$uios-studio`'s starter kit, asset map, and effect recipes directly into `$uios-design` -> `$uios-design-review` -> `$uios-implement` -> `$uios-verify` without weakening any existing contract or fidelity gate.

## 4. Mandatory Telemetry Feedback Loop

At the end of planning, design selection, or delivery, record what worked and what was missing back to UIOS:

```bash
python3 ../../scripts/telemetry_harvester.py log-usage \
  --event-type planning_decision|catalog_miss|workflow_friction|design_shipped \
  --project-id <project-slug> \
  --route express|standard|deep \
  --stage design|preview|implement|verify \
  --summary "<concise summary>" \
  [--missing "<domain>:<exact gap>"] \
  [--style-pack <id>] [--effect <id>] [--repo <repo>]
```

Never let a consumer project silently bypass UIOS or hit a missing style, effect, asset, or framework without logging it back for future UIOS evolution.
