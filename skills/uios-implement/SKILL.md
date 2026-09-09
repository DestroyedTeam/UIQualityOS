---
name: uios-implement
description: Implement an approved UI Quality OS design contract in Web, SwiftUI, UIKit, AppKit, Compose, Android Views, WinUI, Qt, GTK, or related frameworks. Use after task flows, states, semantic tokens, reference frames, and target profiles are frozen.
---

# Implement with UI Quality OS

Read `../../references/kernel.md`, `../../references/workflow.md`, `../../references/design-delivery.md`, `../../references/design-fidelity.md`, the active portion of `../../references/profiles.md`, and the project `.ui-os/project.json`.

For Micro/Standard/Deep, stop unless the project binds an active DirectionLock, Style Fit, DesignPackage, passing design-review receipt, and executable fidelity contract. Run the design-review and UIOS validation immediately before editing; never implement against stale hashes. Mechanical work may reuse the existing frozen contract.

## Bind before coding

Run `python3 ../../scripts/fidelity.py implementation-plan <repo> --run <new-run-id> --json` before implementation. It derives immutable work orders from the actual approved package, not from an implementer's checklist. Read the emitted `implementation-plan.json` and **open the actual approved reference images and interaction prototype**; metadata, filenames and a textual summary do not substitute for seeing the design.

Follow `../../references/implementation-loop.md`. Every work order fixes the exact target/surface/state/environment, reference bytes, component/design/code map, policy, assertions and supporting handoff artifacts. Implement these values rather than translating the design into a merely similar aesthetic. Reuse the approved assets/fonts/icons; do not redraw or substitute them, pick approximate spacing/colors, remove content or simplify interactions without a new approved design.

If the active ContextProfile is an `approved_direction_extension`, also open its frozen parent references and verify the extension binding before coding. Implement only the exact `delivery_targets` and affected cells in the immutable plan; do not fabricate artifacts for deferred targets, remove them from the product contract, or claim they were verified. If shared code makes a deferred target affected, stop and round-trip the scope through design review instead of proceeding under `target_isolated`.

Use `implementation-plan <repo> --run <run-id> --check --json` before each implementation batch and before candidate registration. Any changed lock, review, package, reference or handoff root stops the batch. The plan is coding input only: its existence does not prove that the agent read it or that the UI conforms.

## Implement

For a v0.7 implementation plan with `capability_stage`, follow `../../references/capability-stages.md`: preserve the explicitly implementation-only scope, open the obligation evidence and remediate the exact target gaps. Work orders mark provisional references; those cannot establish final native-font/geometry parity. Keep all shared targets and lane requirements. Coding permission does not authorize replacing the user's installed app, publishing, or closing any capability obligation without a newly reviewed baseline and real runtime evidence.

- Preserve shared flow, action, state, safety, content, and telemetry semantics.
- Map controls, navigation, density, input, motion, icons, and evidence tools through the active native profile.
- Reuse the existing component/design system; add the smallest missing primitives.
- Implement required initial, loading, empty, partial, blocked, error, success, destructive, and recovery states.
- Prefer local recovery and progressive disclosure over global banners and repeated explanations.
- Add stable semantic/accessibility IDs and deterministic synthetic fixtures needed by the evidence matrix.
- Work through every generated cell work order. Establish and compare one representative end-to-end slice before spreading a component/layout pattern across the app; do not defer all visual checks until the end. A slice passing does not waive the rest of the matrix.
- Trace every required semantic surface/state/target to the exact fidelity cell, approved frame, interaction, handoff entry, component/design/code mapping, and environment. Keep the same product semantics across platforms; use each platform's approved frame rather than inventing independent designs.
- Build every required target, then register one immutable implementation candidate binding the plan/design asset roots, source revision/tree, dirty state, exact build hashes, app IDs, adapters, and implementer. Candidate replacement is rejected; after any code/build change, retain the old evidence and use a new run ID. Do not call a frozen handoff an implementation candidate.
- Launch deterministic fixtures and emit capture bundles for every cell; capture does not decide pass. The fidelity engine must compute screenshots, semantic trees, geometry, tokens/content/assets, interactions, focus, motion, and accessibility against the approved references.
- Run `python3 ../../scripts/ui_os.py fidelity-check <repo> --run <run-id> --json`. Open the generated HTML comparison report and inspect approved/captured/difference pairs plus exact lane/JSON Pointer deltas. Fix implementation, register a new candidate and recompute until every required cell/lane passes or an exact blocker is reported. The diagnostic command intentionally exits nonzero while authority is absent, even if comparison passes; do not retry endlessly against that unchanged infrastructure blocker.
- For any deliberate departure, stop. Record it as a proposal, update editable design, obtain user selection and independent design review, freeze a new package/fidelity contract, and register a new candidate. Never silently make implementation drift the baseline.

## Integrity boundary

For missing Windows tray/JAB observations, native environment/packaged-font
inventory, compiled JVM declarations or early exact-frame comparison, use
`../../references/windows-native-evidence.md`. Run the windowless normal-user
probe only in the product owner's authorized QA session; preserve its unsigned
raw-only status. A new raw probe is not an all-lane production broker.

For missing trust enrollment, owner-operated raw Windows acquisition, or reviewed
closure of a frozen capability stage, read `../../references/authority-closure.md`.
Create unsigned requests only; do not operate privileged signing, fabricate
human presence, invent an adapter, or migrate frozen consumer evidence. Raw
capture signatures and complete JAB trees do not establish all-lane parity.
Bind the consumer's real publish step to the pinned fail-closed verifier as
described in `implementation-loop.md`; do not call an unintegrated skill a hard
delivery guarantee.

If the user separately authorizes a reversible local development installation before formal parity, follow `../../references/macos-local-trials.md` using the product's real installer, rollback/data backups, exact installed build and native captures. The trial does not close frozen obligations or authorize formal publication. Installation is not UI acceptance; record actual task outcomes and deviations separately.

Do not edit the locked contract/reference/policy, design package/receipt, verifier, capture evidence, baseline, waiver, test/eval expectations, or verdict to make the implementation pass. Leave machine parity, independent review, human acceptance, and release eligibility to the evidence pipeline.
