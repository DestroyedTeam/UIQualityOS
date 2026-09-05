---
name: uios-verify
description: Independently verify UI Quality OS implementations using runtime screenshots, semantic trees, interaction traces, accessibility audits, locked task contracts, cross-platform state parity, and real user-task evidence. Use after implementation or when auditing a UI; remain read-only toward product code and verification criteria.
---

# Verify with UI Quality OS

Read `../../references/evidence-contract.md`, `../../references/design-fidelity.md`, `../../references/kernel.md`, `../../references/design-delivery.md`, the locked project contract, active design/fidelity hashes, immutable implementation candidate, approved target-specific references, and attested runtime artifacts.

## Independence

Operate in an isolated agent/context whenever possible. Do not edit product code, tests, rubric, baseline, waiver, contract, or evidence to obtain a pass. Do not accept implementation rationalizations as evidence.

## Verify

1. Run the fidelity engine’s evidence verification and UIOS validation; preserve their machine results. Fail if the active roots, candidate build, environment, adapter, capture, comparator, or design changed. Treat `comparison_passed=true` with `release_authoritative=false` as provisional/blocked, never verified.
2. Require the exact contract cell set, 100% artifact coverage, all required adapter capabilities, and a computed pass in every required visual/geometry/semantic/tokens/content/assets/interaction/motion/accessibility/focus lane. Missing/unsupported/duplicate/stale is failure.
3. Inspect representative raw approved/runtime PNG pairs, semantic trees, interaction/focus/motion traces, and accessibility audits. Reproduce any measured drift by cell ID; do not accept filenames, self-authored statuses, prose, or source inspection as evidence.
4. Review hierarchy, clutter, affordance, plain language, platform fidelity, decorative noise, and cross-screen consistency as a separate qualitative lane; cite exact artifacts, metrics, and semantic IDs.
5. Issue an immutable candidate/evidence-bound independent fidelity receipt. Do not average scores or let one lane compensate for another.
6. Require a real user receipt/task campaign bound to the same candidate/evidence roots when policy says so; never manufacture it. Run UIOS `release-check` only after the receipt is present.

Return P0/P1/P2 findings, reproduction steps, reference/runtime paths and hashes, measured lane metrics, active design/fidelity/candidate/evidence hashes, affected product/target/flow/state/semantic IDs, and a verdict that distinguishes `pass`, `fail`, `pending`, and `unverified`. Structure reusable findings so a separate `$uios-feedback` curator can append them later, but do not write, close, reclassify, or promote experience events yourself.
