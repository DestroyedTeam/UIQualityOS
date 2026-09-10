# UI Quality OS workflow v0.7

Run UIOS as a bounded evidence loop, not a calendar project and not a style-prompt stack.

## Route first

- **Mechanical:** one known property/token/alignment/clipping fix; no new UI, copy, state, action, motion, component structure, or meaning.
- **Micro:** one reversible component or surface polish decision inside an approved visual language.
- **Standard:** a new surface, motion/interaction, multi-state style change, systemic token change, or work spanning targets.
- **Deep:** a new visual language, major IA/task-flow change, novel cross-platform interaction, or expensive rollout.

Mechanical uses `Discover → Implement → focused Capture/Verify → Report` and stops when the affected-state acceptance check and adjacent accessibility/layout regression pass. It does not scaffold a new project, browse styles, or manufacture design directions.

## Material workflow

1. **Discover** — inspect the real product/runtime, component system, content, state model, targets, constraints, brand evidence, and user task.
2. **Context** — capture evidence-backed audience traits, jobs, frequency, risk, environment, targets/inputs/locales/accessibility, facts, hypotheses, and unknowns. Never infer taste from demographics.
3. **Recall locally** — query bounded historical experience after scope is known. Keep it labeled historical, retain contradictions, and do not use it as freshness or a verdict. Missing recall is non-blocking.
4. **Research now** — the orchestrator initializes a protected run; `$uios-research` retrieves current authority, shipped-flow, craft, accessibility, and material style evidence; `$uios-research-review` independently validates the unchanged run and issues a bound receipt.
5. **Catalog** — for style/layout/iconography/motion/material work, build a task-time Style Catalog from current evidence. Separate observed patterns from product recommendations; attach rendered visual evidence and license status.
6. **Contract and reduce** — initialize `.ui-os/`; freeze shared jobs, flow/action/state semantics and targets. Produce a delete/merge list before adding treatment.
7. **Fit and explore** — resolve ContextProfile + ExperienceTemplate + one base StylePack + at most two compatible influences + target profiles. Produce structurally distinct high-fidelity directions at the mode budget, with fit/anti-fit, hard gates, target mappings, unknowns, and rejections. If this is a user-approved extension of a real frozen direction, first use `migrate-extension`; only a verified direction-preserving v0.5 extension may use the fixed 1/1/1/1 repeat-exploration budget.
8. **Human select** — the user explicitly selects or requests changes. The designer cannot self-approve.
9. **Design delivery** — build visual, interaction, and handoff groups described in `design-delivery.md`, including the executable fidelity contract with exact target-specific references, cell matrix, environments and assertions. Low-fidelity-only fallback is not implementation-ready.
10. **Design review and freeze** — isolated `$uios-design-review` validates the exact content-addressed package. A passing bound receipt plus human selection freezes and activates the DirectionLock. For an evidenced native-capability deadlock only, `capability-stages.md` permits a separately scoped `implementation_only` receipt with unchanged runtime blockers; a design defect is not eligible for that route.
11. **Derive implementation work orders** — run `fidelity.py implementation-plan` against the already frozen package. It projects every cell's approved reference, ten required lanes, exact policy, environment and component/handoff mapping. Open the actual visual/prototype artifacts. Read `implementation-loop.md`; never add a fidelity contract after the review/freeze that is meant to authorize it.
12. **Implement and bind** — `$uios-implement` checks the plan before each batch, compares a representative slice early, implements all work orders, then registers an immutable plan/design/source/build/adapter-bound candidate. Changed builds need a new run ID; a design departure needs a new design round trip and freeze. Prose never waives the active contract.
13. **Capture and compare** — run the exact candidate build and deterministic fixtures across every required cell. Collect attested screenshots, semantic trees, tokens/content/assets, focus/interaction/motion traces, and accessibility audits. The fidelity engine computes every lane against the cell’s approved reference.
14. **Verify** — isolated `$uios-verify` revalidates machine parity and representative raw pairs, then issues a candidate/evidence-bound review receipt. Machine, independent review, and human acceptance stay separate.
15. **Human accept** — when required, the user accepts the exact candidate/evidence roots; no editable status field can substitute for the bound receipt.
16. **Round trip** — accepted coded changes get a new editable package, fidelity contract, review, and freeze; accidental drift remains release-blocking.
17. **Release check** — compute release eligibility from the full hash/evidence chain. Keep `delivery_release_eligible` separate from `product_release_eligible`; deferred targets always block the latter. Do not trust self-reported verdict strings.
18. **Report** — run `ui_os.py fidelity-check --run` for the exact run, even if not yet active. Open its reference/capture/difference gallery; show readiness stage, failed lane/rule, cell, JSON Pointer delta, artifact, metric, hash and reproduction. Never replace evidence with one aesthetic score or call diagnostic generation a delivery pass.
19. **Learn / resolve** — `$uios-feedback` appends explicit feedback, reusable evidence-bound findings, and independently verified outcomes. It never silently changes policy or the catalog.

## Freshness and update boundary

Task-time style intelligence refreshes on material use and source/tool/platform change; a TTL is only a backstop. Stable taxonomy, kernel, profiles, or baseline packs change only through `$uios-refresh` with live sources, regression evidence, explicit approval, versioned installation, and rollback. A current run may pin a new direction without promoting it globally.

## Design package gate

Standard/Deep implementation requires all of the following:

- evidence-backed ContextProfile and current reviewed research/catalog;
- mode-appropriate, structurally distinct rendered directions;
- explicit human direction selection;
- editable high-fidelity source and rendered preview truth;
- executable/clickable critical happy and recovery path;
- component/state coverage and target-native mappings;
- semantic tokens, copy, responsive/adaptive, motion/reduced-motion, focus/accessibility specs;
- component-to-code and asset/license maps;
- content-addressed package, DirectionLock, independent design-review receipt, and active project binding.
- one executable fidelity contract whose cells exactly cover the package matrix and bind target-specific rendered references, all required comparison lanes, pinned environments, and strict release policy.

For an approved-direction extension, this list still applies to every changed/new cell. New v0.2 migrations separate the approved delta from the inherited total: child package/fidelity coverage is the frozen parent's current-delivery cells union changed/new cells. Eligible unchanged attachments and nested CAS are copied exactly, with immutable parent pins; their baselines/assertions cannot drift. Old design evidence does not authorize new runtime acceptance. Legacy frozen v0.1 extensions keep their original delta-only semantics. Project targets never shrink, shared-impact deltas cannot defer targets, and a scoped delivery cannot become a product-wide release claim.

Micro requires an annotated editable high-fidelity before/after state and interaction delta. Mechanical reuses the current contract.

## Completion semantics

Use the readiness chain:

`contract_ready → direction_selected → design_package_ready → handoff_ready → implementation_authorized → implementation_bound → parity_evidence_complete → machine_parity_passed → fidelity_verified → human_accepted → release_eligible`.

Do not call a frozen design an implementation candidate. Do not use a broad `candidate_ready` label for a material project with no bound build or parity evidence. Schema validity means only that files are parseable. The implementing agent cannot mark its own work verified; manually edited verdict/status strings are never release evidence; a raw observation cannot become stable policy.
