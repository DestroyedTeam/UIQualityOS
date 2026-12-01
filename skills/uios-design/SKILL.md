---
name: uios-design
description: Resolve a project-specific UI art direction and deliver editable high-fidelity visual designs, executable interaction prototypes, and implementation handoff artifacts under UI Quality OS. Use after current pattern/style research has been independently reviewed and before material Web, native, or cross-platform UI implementation.
---

# Design and deliver with UI Quality OS

Read `../../references/kernel.md`, `../../references/style-intelligence.md`, `../../references/ecosystem-and-assets.md`, `../../references/effects-and-craft.md`, `../../references/design-delivery.md`, `../../references/design-fidelity.md`, `../../references/workflow.md`, and the active target sections in `../../references/profiles.md`.

Before using current research, verify its exact independent review receipt with `pattern_intelligence.py verify-review`; stop unless it is unchanged and `pass`.

## Resolve direction

1. Query `python3 ../../scripts/catalog_query.py recommend --product "<summary>" --target <t> [--framework <fw>] [--mood "<mood>"] --json` (or MCP `uios_recommend_kit`) to gather domain-fit StylePacks (16 packs including `neural-console`, `liquid-glass`, `expressive-elastic`, `ambient-hud`, `player-arcade`, `editorial-print`), ExperienceTemplates (14 templates), 2026 open-source UI libraries, icon/CJK font asset stacks, and visual-effect recipes. Record any unfulfilled need as a `catalog_miss` via `telemetry_harvester.py log-usage`.
2. Build an evidence-backed ContextProfile from the current request, real product, audience task traits, brand/content, constraints, targets/inputs/accessibility, and explicit unknowns. Keep historical experience IDs separate from current source IDs.
3. Build the run-scoped Style Catalog; never treat baseline packs or trends as current evidence.
4. Combine one ExperienceTemplate, one dominant StylePack, at most two compatible influences, the shared product kernel, and one native profile per target. Specify explicit 3-mode OS appearance (`System` / `Light` / `Dark` + High Contrast), 100% symmetric icon coverage (paired source/target card grids + monogram fallbacks, never 3-line settings icons), CJK font fallbacks, control micro-craft (Ghost Rail scrollbars, unified dropdown/checkbox/radio/disabled chrome), native window chrome (Windows DWM rounded corners/dark titlebar, macOS vibrancy/squircle), and—for existing-app redesigns—a binding-preservation matrix.
5. Produce structurally distinct high-fidelity directions: one for Micro, two for Standard, three for Deep. Include adjacent critical states, `why_fit`, `why_not`, hard gates, trade-offs, unknowns, target mappings, assets/license, and rejected influences. Do not create palette-only variants. The only exception is a machine-verified `approved_direction_extension`: after `migrate-extension`, preserve the frozen parent signature and render one updated direction under the fixed 1/1/1/1 repeat-exploration budget. A prose claim, style/layout drift, stale parent, or missing approval does not qualify.
6. Render inline visual previews (rendered HTML preview or PNG screenshots) before asking the user to select or request changes; never force selection from unseen file paths in text/voice chat. Do not self-select on the user's behalf.

## Deliver the selected direction

When design-side sufficiency and native runtime availability differ, use `../../references/capability-stages.md`. Draft selection/attachment does not require fake gate passes. The optional v0.5 Style Fit records separately evidenced design assessments and unresolved target capability/font obligations; only an explicitly scoped independent review can authorize implementation. Never mark a fallback reference as native-verified.

Use `../../scripts/design_delivery.py` to create and validate a content-addressed run:

1. `init <repo> --run-id <id> --mode <mode>` after the project contract and passing research receipt are frozen.
2. `cas-import` the actual live source bytes, grounded research manifest, research-review receipt, rendered evidence, and authored artifacts; build the ContextProfile, Style Catalog envelopes, and Style Fit against those exact refs, then `sync`.
3. Render the required directions. Record the user's choice with `select --selected-by human-user:<id>`; never infer this receipt.
4. `attach` visual, interaction, and handoff artifacts. Executable prototypes must provide an action/state manifest and matching `data-uios-state` / `data-uios-action` markup.
5. `validate`, then `submit`; hand the now-immutable run to `$uios-design-review`.

For a direction extension, create a new run with `migrate-extension` rather than `init` or in-place edits. Keep `context.targets` equal to all product targets; author `delivery_targets`, substantive deferred-target reasons, cross-target impact, affected flows, and the exact target/surface/state matrix. Add only changed/new child artifacts; unchanged state evidence remains hash-bound to the parent. Current research, the new states, all hard gates, complete handoff/fidelity, selection, and review remain mandatory.

- editable high-fidelity frames and rendered preview truth;
- component/state board and target/state coverage;
- executable/clickable critical happy and recovery path;
- input/focus/state/async/error/interruption and motion/reduced-motion specifications;
- DTCG-compatible token delta plus `DESIGN.md` rationale;
- component-to-code, platform/responsive, copy/state, accessibility, and asset/license maps;
- frozen DirectionLock and deviation policy.
- exactly one `fidelity_contract` artifact: a `uios.fidelity-contract/v0.5` whose target/surface/state matrix exactly matches the package; each cell binds its own target-specific rendered reference, pinned environment, all required comparison lanes/assertions, component/design/code mappings, and pre-frozen policy.

Figma, Penpot, and Stitch are optional adapters. Without them, deliver editable high-fidelity SVG plus an isolated HTML/CSS/JS prototype; do not downgrade Standard/Deep to low-fidelity wireframes.

Do not reuse a generic preview across target/state cells, invent tolerances after implementation, or allow missing/unsupported required lanes. Do not implement production code, change safety semantics, approve your own artifacts, or call a draft package implementation-ready. Hand the exact run to isolated `$uios-design-review`.
