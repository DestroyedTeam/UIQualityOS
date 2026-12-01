# Motion Intelligence

## Search by purpose

Classify a proposed motion before selecting an API:

- feedback that an action was received;
- state transition or progress;
- spatial continuity and object relationship;
- focus/attention guidance;
- direct manipulation and gesture physics;
- rare completion/delight;
- decorative atmosphere.

Reject decorative motion by default in operational surfaces. Motion must not delay navigation, conceal state, move a frequent target, or become the only carrier of meaning.

## Four gates

1. **Frequency:** frequent keyboard/navigation/control interactions should normally rely on native feedback. Occasional state changes can carry more motion; rare completion may carry a restrained signature moment.
2. **Purpose:** name the user-understanding or feedback benefit. “Feels premium” alone is insufficient.
3. **Speed:** interaction remains responsive; the first feedback is immediate and the transition does not make the user wait. Derive physical timing from the active platform and distance, not a universal number.
4. **Function:** motion must remain interruptible where input can change the target, preserve readable final-state layout, and avoid layout jumps or competing choreography.

## Required candidate fields

Record trigger, from/to states, affected element, purpose, frequency, platform-native API, duration/spring intent, interruption behavior, loop/stop behavior, reduced-motion variant, non-motion cue, performance risk, and trace/evidence plan.

Use physics/springs when continuity and interruption matter and the native framework supports them. Use short opacity/content transitions for state feedback. Preserve stable geometry for primary actions and frequently read content. Never animate an entire screen merely because a page changed.

## Accessibility

- Detect the system Reduce Motion preference on every target.
- Remove or replace large translation, zoom, parallax, depth simulation, blur travel, sustained oscillation, and nonessential looping.
- Preserve meaning with static state, text, icon, haptic/audio where appropriate, or a short opacity-only change.
- Do not rely on motion for success, error, selection, or focus.
- Test keyboard, pointer, touch/gesture, assistive technology, large text, and reduced motion. A final screenshot cannot prove motion quality; capture a trace or video for material transitions.

## Platform mapping

Share motion intent and state identity, not raw milliseconds or easing curves. Resolve through SwiftUI/UIKit/AppKit, Compose/Views, WinUI/Fluent, Web/CSS/framework, Qt, GNOME, or KDE conventions. Prefer native/system transitions before custom effects.

## Craft calibration by product class

Restraint does not mean lifeless static chrome. Match motion craft and visual dynamism to the product class (see concrete blueprints in `effects-and-craft.md` and `../assets/effects-catalog.json`):

- **Pointer-down immediate response:** Acknowledge press on pointer-down (`scale(0.975)` or crisp highlight in ~80ms) instead of waiting for click release.
- **Interruptible fluid springs:** Prefer velocity-preserving springs or fast ease-out curves (`cubic-bezier(0.22, 1, 0.36, 1)`, 140–240ms) for enter/popover/drawer transitions; avoid sluggish `ease-in` on entering surfaces.
- **System control micro-craft:** Use auto-hiding Ghost Rail smooth scrollbars and hover-reveal splitters where appropriate rather than permanent chunky scrollbars (honoring OS "Always show scrollbars" and High Contrast).
- **Truthful companion presence:** Floating HUDs and non-OS pointers benefit from layered elevation shadows and brief event-triggered action ripples (<= 280ms) on confirmed actions, while staying calm and non-looping when idle.
- **Product-class expressiveness:** Game/media player shells, creative apps, and AI consoles warrant richer hover/focus depth, shared-element selection pills, and calibrated surface lighting than austere compliance forms—always paired with crisp `prefers-reduced-motion` fallbacks.

## Rejections to consider

Looping empty-state icons, success confetti in safety tools, failure shake, global page slides, staggered form load, custom hover lift on every native control, ease-in dropdown entrances, and ornamental particle/background motion usually fail frequency, purpose, or accessibility gates. They may be valid in a different product class only with explicit evidence.
