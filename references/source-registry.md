# Pattern Intelligence source registry

This is a routing registry, not a frozen list of design answers. Verify sources live for each task.

## Tiers

### 0 — Product truth and hard constraints

Current user research, approved task/state semantics, the product component system, exact approved design nodes, brand rules, legal/safety constraints, and accessibility needs outrank external trend evidence. Figma is Tier 0 only when it exposes an exact approved product node; the tool itself is not an authority.

### A — Primary authority

- Apple HIG and developer docs: `developer.apple.com`
- Android/Compose/Material: `developer.android.com`, `m3.material.io`, `design.google`
- Windows/Fluent: `learn.microsoft.com`, `fluent2.microsoft.design`
- Web/WAI: `w3.org`, `w3.org/WAI`, `developer.mozilla.org`, browser-vendor docs
- Qt, GNOME, KDE: `doc.qt.io`, `developer.gnome.org`, `develop.kde.org`
- Framework/component authority: official framework, design-system, or component-registry docs

Use for platform behavior, API capability, accessibility, compatibility, and normative rules. One publisher's domains count as one publisher.

### B — Shipped-product evidence

- Mobbin MCP/site for searchable shipped screens and flows when available and licensed.
- Page Flows or an equivalent flow-recording database.
- Directly observable production product flows, release notes, and public design-system examples.

Use to see how a task is actually expressed across adjacent screens and states. Popularity is not proof of usability. Do not copy a product's brand, copy, exact layout, or assets.

### C — Implementation and craft

- Motion/framework documentation and maintained examples.
- Chrome/platform engineering case studies.
- Storybook manifests and live stories from the current project.
- The project's own component registry; shadcn MCP is one optional Web registry, not a universal cross-platform design system.
- High-quality implementation case studies and Codrops-style experiments.

Use to understand feasibility, vocabulary, performance, and interaction craft. Experimental demos are inspiration until adapted and verified.

### D — Trend signal

Curated galleries, awards, portfolios, social posts, and generative design feeds can reveal vocabulary and emerging aesthetics. Treat them only as `inspiration`. They cannot create a hard rule, token, accessibility exception, or baseline.

## Optional design tools

- **Figma MCP:** editable frames/components/variables and code/design context. It does not know the product design system unless connected and does not emit production-perfect native code.
- **Google Stitch:** multi-screen concepts, variants, and DESIGN.md/code workflows. Generated output remains a candidate.
- **Mobbin MCP:** shipped pattern search; paid availability and returned artifact provenance must be recorded.
- **Storybook MCP:** current project component APIs/stories/tests; current AI/MCP support may be framework-limited, so verify the official page.
- **Component registry MCPs:** discover real component APIs before implementation; never install or copy a component without dependency, license, accessibility, and platform-fit review.

If an optional tool is absent, continue with live web/image search and the existing component system. Do not install a plugin or paid service merely to make the research checklist green.

For Standard/Deep design delivery, absence of an external design tool does not waive high-fidelity artifacts. Use repo-native editable SVG frames plus an isolated executable HTML/CSS/JS prototype and the same content-addressed handoff manifest.

## Product evidence and style catalogs

Tier 0 product truth is not a public URL. Capture runtime screenshots, component stories, approved design nodes, brand rules, user statements, analytics summaries, and repo artifacts as local content-addressed `product-evidence` with product revision, capture tool, privacy status, and hash. Never fabricate an HTTP URL for local truth.

A task-time Style Catalog may reference both remote source IDs and product-evidence IDs. Any adopted visual influence still requires current independent external publishers where the claim is current, plus Tier 0 fit evidence. Store rendered external visuals only inside the licensed task run; reusable StylePacks retain abstract traits, links, receipts, and license boundaries—not another product's screenshots, assets, copy, or exact composition.

Use the packaged taxonomy as a stable vocabulary, not a current-style answer. Refresh current candidates on material use, source hash/version changes, platform/framework/design-tool releases, explicit current/latest requests, superseded sources, or verified contradictory outcomes. Do not silently promote a run-scoped catalog into stable policy.

## Live routing seeds

Treat these as query seeds and open/verify them during the task; never cite this registry as proof that the remote page is still current.

- Apple motion: `https://developer.apple.com/design/human-interface-guidelines/motion`
- Compose animation: `https://developer.android.com/develop/ui/compose/animation/quick-guide`
- Fluent motion: `https://fluent2.microsoft.design/motion`
- Web View Transitions: `https://developer.chrome.com/docs/web-platform/view-transitions`
- Web reduced motion: `https://developer.mozilla.org/docs/Web/CSS/@media/prefers-reduced-motion`
- Figma MCP: `https://developers.figma.com/docs/figma-mcp-server/`
- Stitch skills: `https://github.com/google-labs-code/stitch-skills`
- Mobbin MCP: `https://docs.mobbin.com/mcp/introduction`
- Storybook AI/MCP: `https://storybook.js.org/docs/ai`
- DTCG stable reports: `https://www.designtokens.org/technical-reports/`
- shadcn registry MCP: `https://ui.shadcn.com/docs/mcp`
- 21st.dev Magic MCP & community blocks: `https://21st.dev/`
- Base UI (headless React 1.0): `https://base-ui.com/`
- Ark UI / Zag.js (multi-framework headless): `https://ark-ui.com/`
- Tailwind CSS v4: `https://tailwindcss.com/`
- HeroUI v3 & MCP: `https://www.heroui.com/`
- Open animated registries (Origin UI, Magic UI, React Bits, Cult UI, Motion Primitives, Animate UI, Kokonut UI, Kibo UI): `https://originui.com/`, `https://magicui.design/`, `https://reactbits.dev/`, `https://www.cult-ui.com/`, `https://motion-primitives.com/`, `https://animate-ui.com/`, `https://kokonutui.com/`, `https://www.kibo-ui.com/`
- Motion & interactive vector engines (Motion, GSAP, Rive, dotLottie, Three.js): `https://motion.dev/`, `https://gsap.com/`, `https://rive.app/`, `https://dotlottie.io/`, `https://threejs.org/`
- Open icon & brand registries (Lucide, Phosphor, Tabler, Hugeicons, Iconify, Simple Icons): `https://lucide.dev/`, `https://phosphoricons.com/`, `https://tabler.io/icons`, `https://hugeicons.com/`, `https://iconify.design/`, `https://simpleicons.org/`
- Cross-platform desktop & mobile frameworks (Tauri v2, GPUI, Slint, Iced, Dioxus, Compose Multiplatform, Flutter, Expo, Lynx, Avalonia): `https://v2.tauri.app/`, `https://www.gpui.rs/`, `https://slint.dev/`, `https://iced.rs/`, `https://dioxuslabs.com/`, `https://www.jetbrains.com/compose-multiplatform/`, `https://flutter.dev/`, `https://expo.dev/`, `https://lynxjs.org/`, `https://avaloniaui.net/`
- Page Flows: `https://pageflows.com/`
- Codrops current craft/experiments: `https://tympanus.net/codrops/hub/`
- Design engineering motion craft reference: `https://animations.dev/`

## Source record

For public pages, prefer `fetch-source` so the run owns the actual response bytes and receipt. For browser/MCP/authenticated design-tool evidence, use `capture-source --tool <producer>` and keep it classified as `tool-export`; it cannot alone establish freshness. For every influential source record canonical URL, publisher, tier, classification, query, retrieval method/time, full-page/artifact-open status, content hash, revision date if published, affected targets, claims used, and license/copy status. Keep direct quotations minimal; store paraphrased evidence and links.
