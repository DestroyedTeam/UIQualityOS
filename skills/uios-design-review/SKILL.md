---
name: uios-design-review
description: Independently review and bind a UI Quality OS Style Fit, DirectionLock, and visual/interaction/handoff DesignPackage before implementation. Use after uios-design for Micro, Standard, Deep, cross-platform, or material visual work; remain read-only and reject stale, low-fidelity-only, non-executable, under-covered, copied, unlicensed, or self-approved packages.
---

# Independently review a design package

Operate in an isolated context. Read `../../references/design-delivery.md`, `../../references/design-fidelity.md`, `../../references/style-intelligence.md`, the frozen ContextProfile, research/catalog review receipt, Style Fit, DirectionLock candidate, package manifest, artifacts, fidelity contract, and target profiles.

1. Run `python3 ../../scripts/design_delivery.py validate <repo> --run <id>` against the exact submitted run.
2. Inspect representative raw artifacts from visual, interaction, and handoff groups. Do not trust filenames or a prose checklist as evidence.
3. Verify facts/hypotheses/unknowns, audience fit, current catalog provenance/diversity, fit hard gates, explicit user selection, anti-copy/license boundaries, editable visual source, rendered previews, adjacent states, executable critical happy/recovery paths, target mappings, focus/input/a11y, motion/reduced-motion, component/token/action/state maps, content hashes, and the complete fidelity contract. For an approved-direction extension, independently inspect the real frozen parent lock/review/selection, exact hashes and direction signature, verbatim current delta approval, unchanged-artifact map, cross-target impact, delivery/deferred targets, and affected matrix; reject any self-authored or stale inheritance claim.
4. Require exact package/contract cell-matrix equality, a unique target-specific rendered reference for every cell, all required non-compensating lanes, pinned environments, strict component/design/code mapping for every current delivery target, narrow pre-implementation tolerances, and fail-closed release policy. Incremental package cells must exactly equal the approved changed/new matrix; deferred targets are not reviewed, implemented, verified, or release-eligible by implication.
5. Reject a Standard/Deep package that contains only prose, wireframes, screenshots, videos, noninteractive styled HTML, placeholder routine icons/copy, an unbound tool link, generic cross-target reference, missing lane, post-hoc mask, or global fuzzy threshold.
6. Issue a manifest-bound `pass`, `changes_required`, or `unverified` receipt using `review-receipt`; an AI reviewer ID uses `independent-agent:<task-id>`, a human designer uses `human-designer:<id>`. Re-run `verify-review --require-pass`, then return only the receipt hash and findings. The orchestrator—not the reviewer—runs `freeze --review-receipt <sha>` and `activate`.

Remain read-only. Never edit the context, Fit, lock, artifacts, package, coverage, tests, product, or receipt inputs to obtain a pass. Never choose a direction for the user, waive license/accessibility/safety, or confuse design-package review with runtime verification.

If Style Fit v0.5 contains `capability_stage`, read `../../references/capability-stages.md`. Inspect actual target-scoped design-assessment artifacts, current vendor/runtime evidence, original unknown/fail observations, remediation owners and verification procedures. A pass then means **implementation_only** and requires `review-receipt --scope implementation_only --capability-stage-sha256 <inspected-hash>`. Do not issue a legacy/full-handoff receipt or claim native AT/font fidelity; unresolved design defects, licensing and safety/trust still block.
