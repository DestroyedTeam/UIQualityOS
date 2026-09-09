---
name: uios-verify
description: Independently verify UI Quality OS implementations using runtime screenshots, semantic trees, interaction traces, accessibility audits, locked task contracts, cross-platform state parity, and real user-task evidence. Use after implementation or when auditing a UI; remain read-only toward product code and verification criteria.
---

# Verify with UI Quality OS

Read `../../references/evidence-contract.md`, `../../references/design-fidelity.md`, `../../references/kernel.md`, `../../references/design-delivery.md`, the locked project contract, active design/fidelity hashes, immutable implementation candidate, approved target-specific references, and attested runtime artifacts.

## Independence

For an implementation-only capability stage, inspect `../../references/capability-stages.md` and the plan's unresolved obligations. Unsupported native AT and provisional target-font references cannot pass their fidelity lanes even if an adapter returns matching observations. Do not turn a staged design-review pass into runtime approval or compensate with another target's results.

Operate in an isolated agent/context whenever possible. Do not edit product code, tests, rubric, baseline, waiver, contract, or evidence to obtain a pass. Do not accept implementation rationalizations as evidence.

## Verify

Use `../../references/windows-native-evidence.md` for the v0.10 executable
Explorer UIA / Compose JAB workbench, native sampling, compiled-symbol parsing
and raw pixel comparison. Reject provider substitution, ambiguous selectors,
unknown environment values and unauthenticated promotion to formal release.

When authority or capability closure is involved, read
`../../references/authority-closure.md`. Verify external role enrollment and the
same exact roots; the v0.9 signed Windows observation remains raw-only. Distinguish
Explorer-owned tray UIA, framework-specific content such as Compose JAB, actual
screen-reader task evidence, and the still-required full-lane adapter. A closure
receipt validates a new design's debt mapping, not runtime release acceptance.

For explicitly authorized local trials, `../../references/macos-local-trials.md` provides ScreenCaptureKit/AX acquisition bound to actual PID/window/build and immutable installation records. Review those as local diagnostic/task evidence only, never issue a formal parity/release receipt from them. Preserve the complete formal failures and separate installed, observed, task-reviewed and release-authoritative claims.

1. Run the fidelity engine’s evidence verification and UIOS validation; preserve their machine results. Fail if the active roots, candidate build, environment, adapter, capture, comparator, or design changed. Treat `comparison_passed=true` with `release_authoritative=false` as provisional/blocked, never verified.
2. Require the exact contract cell set, 100% artifact coverage, all required adapter capabilities, and a computed pass in every required visual/geometry/semantic/tokens/content/assets/interaction/motion/accessibility/focus lane. Missing/unsupported/duplicate/stale is failure.
3. Run `ui_os.py fidelity-check <repo> --run <run-id> --json` to expose per-cell failures even before activation. Check that the candidate binds the machine-generated implementation plan and full design asset root. Inspect the complete required-cell gallery of raw approved/captured PNG pairs; zoom every failure and critical state and examine its semantic tree, interaction/focus/motion traces and accessibility audit. Reproduce drift by cell ID and JSON Pointer; do not accept filenames, self-authored statuses, prose, source inspection or generated diagnostic images as runtime evidence.
4. Review hierarchy, clutter, affordance, plain language, platform fidelity, decorative noise, and cross-screen consistency as a separate qualitative lane; cite exact artifacts, metrics, and semantic IDs.
5. Issue an immutable candidate/evidence-bound independent fidelity receipt. Do not average scores or let one lane compensate for another.
6. Require a real user receipt/task campaign bound to the same candidate/evidence roots when policy says so; never manufacture it. Run UIOS `release-check` only after the receipt is present.

Return P0/P1/P2 findings, reproduction steps, reference/runtime paths and hashes, measured lane metrics, active design/fidelity/candidate/evidence hashes, affected product/target/flow/state/semantic IDs, and a verdict that distinguishes `pass`, `fail`, `pending`, and `unverified`. Structure reusable findings so a separate `$uios-feedback` curator can append them later, but do not write, close, reclassify, or promote experience events yourself.
