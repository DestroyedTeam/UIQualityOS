# Visual Effects, Materials, Native Chrome & Micro-Craft

UI Quality OS balances operational restraint with genuine visual polish. Machine-readable implementation blueprints live in `../assets/effects-catalog.json` (`schemas/effects-catalog.schema.json`).

Every effect recipe specifies:
- `purpose` (why it helps comprehension, spatial orientation, or tactile directness),
- concrete per-platform `implementation_recipes` (CSS, SwiftUI, WinUI 3 / Win32 DWM, Compose, Qt),
- `parameters` & `performance_budget`,
- mandatory `reduced_motion_fallback` and `high_contrast_fallback`, and
- explicit `avoid_when` boundaries.

## 1. Platform Materials & Native Window Chrome

- **Liquid Glass & Translucent Spatial (`apple-liquid-glass-surface`)**:
  - Combine calibrated translucency (`backdrop-filter: blur(22px) saturate(160%)` / macOS `NSVisualEffectView` / SwiftUI `.glassEffect()`), continuous squircle corners, and a 1px specular top/edge rim.
  - Enforce a >= 72% effective backing scrim so text contrast always exceeds WCAG AA (4.5:1). Fall back to solid opaque surfaces under Reduce Transparency or High Contrast.
- **Windows 11 Native DWM Chrome (`windows-dwm-mica-rounded-chrome`)**:
  - Never leave cross-platform desktop frameworks (Compose, Qt, Tauri, Electron) with square legacy Win32 corners or bright white titlebars in dark mode.
  - Wire `DWMWA_WINDOW_CORNER_PREFERENCE` (`DWMWCP_ROUND`), `DWMWA_USE_IMMERSIVE_DARK_MODE` (synced live with System/Light/Dark), and Mica/Acrylic system backdrops, switching cleanly to OS High Contrast colors when `SPI_GETHIGHCONTRAST` is active.
- **Restrained Ambient Mesh Depth (`neural-ambient-mesh-depth`)**:
  - For futuristic / AI developer consoles, layer soft radial mesh gradients (<= 12% alpha) over deep obsidian-slate surfaces (`#0B0E14`) with crisp 1px card borders and layered soft elevation shadows—achieving futuristic polish without neon glare.

## 2. Control Micro-Craft (Eliminating "Crude Default" Feel)

- **Ghost Rail Auto-Hiding Smooth Scrollbar (`ghost-rail-transient-scrollbar`)**:
  - Replace clunky permanent scrollbars with a transparent 12px hit band and slim 6px->8px translucent rounded thumb that fades in smoothly on scroll/hover and fades out after ~650ms idle (while respecting OS "Always show scrollbars" and High Contrast settings).
  - Style split-pane handles to stay invisible until hovered rather than showing dotted legacy bars.
- **Cross-Surface Unified Control Grammar (`unified-control-chrome-parity`)**:
  - Govern buttons, comboboxes/dropdowns (and their popup menus), checkboxes, radio buttons, switches, sliders, and focus rings from ONE shared token/style sheet across main views AND settings dialogs.
  - Disabled controls must visually dim text, icon, border, and fill together and explain why unavailable.
- **3-Mode System Appearance Engine (`three-mode-system-appearance-engine`)**:
  - Default every desktop and web app to `System` (live OS appearance tracking) plus explicit `Light` and `Dark` choices and High Contrast parity.
  - Bind ALL icons to semantic foreground tokens (`currentColor` / `onSurface`) so toolbar glyphs never disappear against dark surfaces.

## 3. Fluid Physics, Lighting & Presence

- **Pointer-Down Immediate Tactile Response (`pointer-down-immediate-tactile`)**:
  - Acknowledge press immediately on pointer-down (`scale(0.975)` / 80ms crisp highlight) instead of waiting for click release.
- **Interruptible Velocity-Aware Springs (`velocity-aware-interruptible-spring`)**:
  - Use snappy springs or fast ease-out curves (`cubic-bezier(0.22, 1, 0.36, 1)`, 140–240ms) for enter/popover/drawer motion; never use sluggish `ease-in` on entering UI or animate 100+/day keyboard recall actions slowly.
- **Shared-Element Continuity (`shared-element-layout-morph`)**:
  - Use `layoutId`, CSS View Transitions, `matchedGeometryEffect`, or Compose `SharedTransitionLayout` for sliding tab pills and master-detail focus continuity.
- **Pointer-Tracking Spotlight & Specular Hover (`cursor-reactive-spotlight-card`)**:
  - Subtle rAF-throttled radial sheen along interactive showcase/harness cards, falling back to crisp static border tint under reduced motion.
- **Ambient Companion HUD & Truthful Pointer Presence (`ambient-companion-pointer-presence`, `compact-floating-hud-bar`)**:
  - Make floating companion HUDs compact (36–44px collapsed pill), non-activating, and clearly distinct from human OS cursors via geometric beacon silhouettes, multi-layer contact + ambient shadows, dual-contrast rims, and event-triggered ripples (never fake idle looping spinners).
- **Rich Hybrid Cards & Target-Aware Compatibility Prompts (`rich-hybrid-card-and-compatibility-prompt`)**:
  - Separate body text preview and typed attachment chips (image/PDF/file) inside one card; when a receiving field only supports plain text, present an inline choice ("Paste Plain Text" vs "Cancel") instead of silently dropping attachments.
