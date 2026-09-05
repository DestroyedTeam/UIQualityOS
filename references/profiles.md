# Composable target profiles v0.5

Profiles map one selected DirectionLock to native target expression. Every material design package declares shared semantic surface/action/state IDs and then a per-target mapping for navigation topology, concrete density, controls, typography API, icon provider, materials, input/focus, adaptive behavior, motion, and evidence capture. Cross-platform coherence never requires pixel identity.

Each target also supplies its own approved rendered reference cells and a conforming fidelity adapter. Adapters capture normalized facts and artifacts only; the shared fidelity engine owns comparison policies and verdicts. A missing required adapter capability is `unsupported` and blocks release rather than silently skipping the lane.

## Web

Resolve responsive layout, URL/history, DOM semantics, mixed input, WCAG 2.2, and ARIA/APG interaction. Prefer the project's component library. Capture with Playwright/ARIA snapshots and an accessibility scanner. Storybook is optional and currently most useful for React component states.

Bind editable frames and prototype routes to semantic DOM/component IDs, responsive breakpoints, component states/stories, token roles, focus order, reduced-motion behavior, and code ownership.

Pin Playwright browser/OS/font set, viewport, device scale, color scheme, locale, text scale, reduced motion, and clock for each reference cell. Capture a real PNG, ARIA snapshot, computed token/content/asset facts, focus/interaction trace, motion trace, and accessibility scan from the registered build.

## Apple

### iOS/iPadOS

Use touch-first safe-area behavior, Dynamic Type, system navigation/sheets, SF Symbols, and accessibility APIs.

### macOS

Use resizable windows, menu commands, keyboard shortcuts, sidebar/split views where appropriate, pointer/hover behavior, comfortable desktop density, and native file/system affordances. Do not reuse mobile navigation blindly.

Use SwiftUI/XCTest/XCUITest or AppKit equivalents for fixtures, screenshots, semantic inspection, and accessibility audits.

Bind design nodes to SwiftUI/UIKit/AppKit component and accessibility IDs, native command/menu placement, window/size-class states, SF Symbol or licensed asset sources, Dynamic Type/text scaling, focus, and Reduce Motion.

Pin OS/runtime, device/window, scale, locale, appearance, text size, accessibility preferences, and font set. Use deterministic launch arguments/fixtures with XCUITest screenshots and element snapshots; include accessibility audits and focus/input/motion traces.

## Android

Use capability/window-size adaptation, system Back, Compose/View semantics, Material components as the native mapping, TalkBack, font scaling, and touch/keyboard alternatives. Adapt at component/pane level instead of cloning a screen per device.

Specify phone/tablet/foldable reflow, navigation container, Compose/View component mapping, Material token aliases, touch/keyboard/controller paths, semantics, and reduced-motion behavior.

Pin emulator/device image, window size/density, locale, font scale, theme, accessibility preferences, and animation clock. Capture Compose/View semantics and device pixels from the registered APK/AAB build, plus interaction, focus, motion, and accessibility facts.

## Windows

Use WinUI/Windows conventions such as NavigationView, CommandBar, access keys, visible focus, high contrast, keyboard-first paths, UI Automation, and Narrator. Preserve the shared product flow while mapping commands naturally.

Map semantic IDs to WinUI/WPF/Win32 components as applicable, command placement, window states, UIA roles/names/actions, Fluent token aliases, High Contrast, keyboard, pointer, and motion preferences.

Pin Windows/runtime build, window/density, theme/High Contrast, locale, text scale, input, renderer, and fonts. Capture registered package pixels, UI Automation tree, invoke/focus traces, motion evidence, and accessibility results.

## Linux

Linux is not one visual platform. Select GNOME/libadwaita, KDE/Kirigami, or a documented generic system profile. Respect system font, palette, portal, keyboard, and assistive-technology conventions.

Name the selected shell/toolkit dialect and bind component, icon, theme, focus, keyboard, adaptive, and accessibility mappings; a generic cross-platform screenshot is not a Linux mapping.

Pin distribution/session/toolkit/style/renderer/font versions plus window, scale, theme, locale, and accessibility preferences. Capture target-specific pixels and the selected toolkit accessibility/interaction facts.

## Qt

Qt is a framework adapter. Select one target style and native/system capabilities; do not import or mix multiple Quick Controls styles. Expose QAccessible/Accessible semantics and capture QTest/QAccessible evidence. A Qt build for macOS still uses the macOS platform profile plus the Qt adapter.

Map semantic IDs to QML/C++ types, properties, signals/actions, states, QAccessible roles, token aliases, selected native/platform style, input/focus behavior, and fixtures. A single Qt skin must not erase required target-native expression.

Use QTest/QAccessible and window capture or Squish verification against the target-specific approved frame. Record Qt/style/platform/renderer/font versions and keep QML/Qt animation timing deterministic where possible.

## Profile selection examples

```text
macOS SwiftUI = kernel + product + apple.macos + desktop + pointer/keyboard + swiftui
Android Compose = kernel + product + android + adaptive + touch/keyboard + compose
Windows Qt = kernel + product + windows + desktop + pointer/keyboard + qt
Linux GNOME GTK = kernel + product + linux.gnome + desktop + pointer/keyboard + gtk
Web React = kernel + product + web + responsive + mixed-input + react
```
