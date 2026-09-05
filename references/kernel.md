# UI Quality OS kernel v0.5

## Purpose

Maintain one product experience across targets without forcing every platform to render the same pixels.

The resolved contract is:

```text
kernel + product contract + ContextProfile + ExperienceTemplate
+ DirectionLock + DesignPackage + FidelityContract
+ platform/form-factor/input profiles + framework/capture adapter
```

Qt, SwiftUI, Compose, WinUI, and Web frameworks are adapters, not separate design systems.

## Shared invariants

These meanings MUST remain identical across targets:

1. User jobs, flow IDs, entry conditions, success outcomes, and exits.
2. Action IDs, effects, risk, idempotency, confirmation, and recovery.
3. State IDs, severity, scope, affected capabilities, and transitions.
4. Information priority: one primary navigation per scope and one primary action per task surface.
5. Safety semantics, reversibility, failure recovery, and no false success.
6. Accessible name, role, value, state, action, logical focus order, non-color cues, scaling, and reduced-motion behavior.
7. Message meaning. A profile may shorten or localize copy but MUST NOT change optional into required, advisory into error, or a local blocker into a global blocker.
8. Semantic tokens such as `color.intent.danger.text` and `space.relationship.related`; physical values are resolved by profiles.
9. Stable telemetry event and semantic element IDs.
10. Evidence integrity and separation between implementer and verifier.
11. The approved design is release truth: every required target-specific surface/state/environment cell must bind an approved reference and pass all non-compensating fidelity lanes before release.

## Profiles

A profile MAY override native control mapping, navigation container, command placement, window/back behavior, concrete density, input behavior, typography API, icon provider, motion parameters, and evidence tools.

A profile MUST NOT override flow meaning, action effects, state scope, blocking targets, safety outcomes, accessibility semantics, or telemetry identity.

A profile also MUST NOT silently relax a fidelity assertion, replace a target-specific reference, skip an unsupported required capture capability, or accept runtime output as its own baseline. Physical differences are approved in the target reference and comparison policy before implementation.

Select one platform authority per target. Never blend Apple HIG, Material, Fluent, GNOME, and KDE as a visual buffet.

## Scope and reduction rules

- Render a persistent state once at its narrowest truthful scope.
- Never repeat the same issue in a banner, pill, rail, body, and next-step panel.
- Use a stepper only for a genuinely ordered, bounded flow; do not duplicate an existing primary navigator.
- Put validation and recovery next to the affected control.
- A disabled primary action requires an adjacent reason and recovery action.
- Operational software defaults to working surfaces, not marketing heroes.
- Use progressive disclosure for technical detail, not for critical conditions or recovery.
- Remove any panel, card, illustration, label, or motion that does not help the user operate, decide, understand state, or recover.

## Tokens

Share semantic intent; resolve physical values per profile:

```text
core intent tokens -> product semantic tokens -> platform aliases
```

Prefer DTCG-compatible JSON for machine exchange. Do not hard-code a cross-platform 44pt/48dp/24px value as if physical units were interchangeable.

## Conflict order

1. Law, privacy, data safety, irreversible risk.
2. Accessibility, user preferences, and device capability.
3. Kernel task/state/action semantics.
4. Active platform convention.
5. Product brand intent.
6. Local art direction.
7. Trends and generator defaults.

Every exception needs an owner, rationale, affected targets, expiry/revisit condition, and independent review.

## Art-direction boundary

The kernel defines product meaning and stable semantic quality rules. It does not contain the current visual trend catalog. StylePacks describe abstract visual/motion grammar; ExperienceTemplates describe task topology; ContextProfiles bind evidence-backed project and audience facts; DirectionLocks freeze their project-specific composition. Platform profiles may change physical expression without forking product meaning.
