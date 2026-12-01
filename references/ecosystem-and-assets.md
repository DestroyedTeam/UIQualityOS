# Open-Source UI Ecosystem & Curated Asset Library (2026)

UI Quality OS ships machine-readable, schema-validated catalogs so agents never default to outdated boilerplate or inconsistent ad-hoc assets:

- Open-source libraries, frameworks, registries & AI MCPs: `../assets/ecosystem-catalog.json` (`schemas/ecosystem-catalog.schema.json`)
- Icon families, semantic icon rules, CJK font stacks, media & brand checklists: `../assets/asset-catalog.json` (`schemas/asset-catalog.schema.json`)
- Query & recommendation CLI: `python3 scripts/catalog_query.py search|recommend|validate-catalogs`
- Cross-harness MCP tools: `uios_recommend_kit`, `uios_search_catalog`, `uios_validate_catalogs`

## 1. Open-Source Web & Cross-Platform UI Landscape

### Headless Accessible Foundations
- **Base UI (`base-ui`)**: Zero-runtime accessible React primitives (primary modern foundation behind `shadcn/ui`).
- **Ark UI / Zag.js (`ark-ui`)**: Finite-state-machine headless components working identically across React, Vue, Solid, and Svelte.
- **React Aria (`react-aria`)**: Industry-leading accessibility, i18n, and pointer/keyboard normalization.
- **Bits UI (`bits-ui`)**: Svelte 5 runes-native accessible primitives backing `shadcn-svelte`.
- **Radix UI (`radix-ui`)**: Established React primitives for legacy compatibility.

### Styling & Source-Owned Component Registries
- **Tailwind CSS v4 (`tailwindcss-v4`)**: Oxide Rust engine with native CSS `@theme` tokens aligned to DTCG JSON, OKLCH scales, container queries, and `@starting-style`.
- **shadcn/ui & Open Registries (`shadcn-ui`)**: Source-owned copy-paste component architecture + official `shadcn MCP`.
- **Specialized Open-Source Registries**:
  - **Origin UI**: Deeply polished everyday operational inputs, switches, tables, and popovers.
  - **Motion Primitives & Animate UI**: Drop-in restrained spring/layout motion wrappers for Base UI, Radix, and React Aria.
  - **Kokonut UI & Cult UI**: High-craft AI workspace components (agent prompt bars, streaming status pills, dynamic docks).
  - **Kibo UI**: Production workspace widgets (file dropzones, code viewers, trees, timelines).
  - **Magic UI, Aceternity UI & React Bits**: Calibrated lighting, aurora/mesh shaders, kinetic text, cursor spotlights, and bento showcase blocks.
- **Full Multi-Framework Systems**: **HeroUI v3** (React Aria + Tailwind v4 + HeroUI Native + first-party MCP), **shadcn-vue / PrimeVue** (Vue 3), **shadcn-svelte** (Svelte 5).

### Animation, Interactive Vector & 3D/Shader Engines
- **Motion (`motion`)**: Interruptible spring physics, `layoutId` shared-element morphs, and gesture handling.
- **Native CSS 2026 (`native-css-2026`)**: View Transitions API, CSS Anchor Positioning, Scroll-Driven Animations, `@starting-style`, and `linear()` springs.
- **GSAP (`gsap`)**: Multi-element timeline choreography, ScrollTrigger, FLIP, and precision SVG morphing.
- **Rive (`rive`)**: Real-time state-machine interactive vector graphics across Web, iOS, macOS, Android, Windows, Linux, and Flutter.
- **Lottie / dotLottie (`lottie-dotlottie`)**: Compact vector micro-animations and onboarding loops.
- **Three.js / React Three Fiber (`three-js`)**: WebGL/WebGPU 3D previews and custom GLSL/WGSL shaders.

### Native Desktop & Universal Mobile Frameworks
- **Rust & Lightweight Desktop**: **Tauri v2** (native shell + system WebView), **GPUI** (Zed GPU-accelerated Rust UI), **Slint** (declarative `.slint` + AccessKit), **Iced** (Elm-architecture Rust GUI), **Dioxus** (full-stack Rust Web/Desktop/Mobile).
- **Multiplatform Engines**: **Compose Multiplatform** (Kotlin/Skia — note Windows JAB packaging, Windows DWM native chrome interop, Linux AT stage, and CI CJK font requirements), **Flutter (Impeller)**, **Avalonia UI** (.NET XAML), **React Native New Architecture + Expo + Tamagui / Uniwind**, **Lynx** (dual-threaded CSS-to-native).
- **Platform Native**: **SwiftUI (macOS 26 Tahoe / iOS 26 Liquid Glass)**, **WinUI 3 / Windows App SDK (Fluent 2)**, **Qt 6 / QML**, **GTK4 / libadwaita**.

### AI Design & Verification MCPs
- **UI Quality OS MCP (`scripts/uios_mcp_server.py`)**: Starter kits, catalog search, usage telemetry, project vault harvesting, and experience recall.
- **21st.dev Magic MCP**, **shadcn MCP**, **Figma MCP**, **Google Stitch MCP**, **Penpot MCP**, **Storybook MCP**, **Playwright MCP / Chrome DevTools MCP**.
- Always treat external MCP outputs as **candidates**, never unchecked release truth: audit WCAG AA contrast, keyboard navigation, semantic tokens, and license boundaries.

## 2. Curated Asset Library Rules

### Iconography & 100% Coverage Symmetry
- Choose ONE primary UI glyph family per platform profile:
  - Cross-platform / Web: **Lucide** (clean geometric strokes), **Phosphor** (6 weights + duotone), **Tabler** (5,000+ technical glyphs), **Hugeicons** (friendly rounded), or **Iconify** (unified offline SVG bundler).
  - Brand & tool logos: **Simple Icons** (monochrome SVG paths).
  - Native system glyphs: **SF Symbols** (Apple platforms only), **Material Symbols** (Android / Material 3), **Fluent System Icons** (Windows).
- **100% Symmetry Rule**: Whenever an entity/provider/harness selector uses icon cards, EVERY item in BOTH source and target collections MUST have an optically uniform icon tile. Never leave missing icons blank or downgrade one side to a raw `<select>` dropdown. Use a deterministic geometric monogram SVG tile for unlisted brands.
- **Semantic Icon Hygiene**: Settings MUST use a gear or horizontal sliders—never a 3-line hamburger/list icon. Disabled controls MUST visually downgrade BOTH icon and label together alongside an inline explanation.

### Typography & CJK Font Packaging
- Always specify explicit CJK fallbacks alongside Latin UI and monospace stacks (`PingFang SC`, `Microsoft YaHei UI`, `Noto Sans CJK SC`, `Source Han Sans SC`).
- Enable `tabular-nums` for counters, timers, progress bars, and comparison tables.
- **CI Font Guard**: Headless Linux CI runners frequently omit CJK fonts, causing scaled CJK layout tests to measure missing-glyph tofu boxes instead of real layout widths. Document and install `fonts-noto-cjk` (or bundle verified fonts) in CI.

### Unified Brand Surface Checklist
Ensure one coherent product mark across: launcher icon (`.icns`/`.ico`/PNG), menu bar / system tray monochrome template (tested in Light, Dark, and High Contrast), window/taskbar identity, About view, installer/shortcut, and web favicon. Never ship an inherited upstream/unrelated template icon.
