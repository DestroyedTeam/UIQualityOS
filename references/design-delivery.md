# Design Delivery Contract v0.10.4

Material UI work is not ready for implementation when only prose, low-fidelity wireframes, or isolated screenshots exist. Use `scripts/design_delivery.py` and the schemas under `schemas/` to create a content-addressed, reviewable design run.

## Readiness chain

```text
contract_ready
→ direction_selected
→ design_package_ready
→ handoff_ready
→ implementation_authorized
→ implementation_bound
→ parity_evidence_complete
→ machine_parity_passed
→ fidelity_verified
→ human_accepted
→ release_eligible
```

Schema validity is not implementation readiness. `Standard` and `Deep` fail closed before implementation if the active direction or package is missing, stale, not independently reviewed, or not explicitly selected by the user.

When the remaining blocker is an evidenced native runtime capability rather than a design defect, `capability-stages.md` defines an opt-in **implementation-only** review/freeze route. It retains unknown/fail observations and target/reference obligations, rather than relabeling them as passed. Ordinary full handoffs still require resolved gates; neither type of design activation proves runtime release.

## Approved-direction extensions

Use an incremental extension only when a user has already selected a real frozen direction and explicitly approves a named delta. Never hand-edit an old draft into compliance. Create `schemas/extension-scope.schema.json`, preserve the approval quote in a UTF-8 file, and run:

```text
design_delivery.py migrate-extension <repo> \
  --from-run <old-draft> --new-run <new-run> --parent-run <frozen-run> \
  --scope-file <uios.extension-scope-v0.1.json> \
  --approval-evidence <conversation.txt> --selected-by human-user:<id> \
  --approved-at <timestamp> --approval-note <verbatim-approved-text>
```

Migration clones the draft and leaves the source run byte-for-byte unchanged. The new ContextProfile binds the parent DirectionLock, review and package hashes, old human selection, direction signature, current delta approval, unchanged parent artifacts, affected flows/cells, and two different target sets:

- `context.targets` remains the complete product support contract;
- `delivery_scope.delivery_targets` is the exact target set receiving new design, implementation, and fidelity evidence now;
- every omitted product target appears in `deferred_targets` with a substantive reason and is explicitly **not claimed**;
- `cross_target_impact=shared` requires every project target in both delivery scope and delta; a reviewed `target_isolated` delta may touch only one target without deleting other targets from total coverage;
- **Delta:** `delivery_scope.affected_matrix` and `direction_extension.delta.affected_matrix` contain only changed/new cells, not unchanged parent cells. `affected_flows` likewise names the current change;
- **Inherited total:** new migrations emit `uios.approved-direction-extension/v0.2`. `package.coverage.target_state_matrix` must equal the frozen parent's cells for the current delivery targets **union** the delta. Key flows retain parent flows plus delta flows, without duplicates. The successor fidelity contract must equal this **total**, not the delta;
- migration copies every eligible unchanged state-scoped parent attachment and nested prototype CAS into the new run, retaining its exact ID, metadata and bytes. It does not copy the old run-bound fidelity contract. Conflicting draft attachment IDs reject rather than overwrite evidence;
- new visual/interaction artifacts may describe only changed/new cells. Inherited attachments are allowed outside the delta only when they exactly match the pinned parent. The newly authored aggregate fidelity contract covers the total. Missing inherited attachments or undeclared replacements reject.

For example, nine unchanged parent cells plus 27 new Windows states means
`affected_matrix=27`, `package coverage=36`, `fidelity cells=36`. Do not put all 36
in `affected_matrix` merely to keep the old nine: that declares them changed and
correctly makes their artifacts ineligible for unchanged reuse. If an old cell
really changes, include it in the delta, re-author its artifacts and obtain
review; the union counts it only once. A wholly replaced parent still requires
ordinary full exploration when no unchanged state-scoped artifacts remain.

Rebind `design_run_id`, `context_sha256` and `design_artifacts_sha256` to the new
run. These are content bindings, not immutable policy values. Keep the exact
root and release rules, retained cell lanes/policies and environments. Unchanged
cells retain their exact references, assertions and component mappings; changed
cells require explicit delta approval and new design review. Legacy frozen
v0.1 extensions retain their original delta-only interpretation; do not rewrite
their schema or evidence to migrate them in place. Copied design evidence is not
fresh runtime acceptance: the total matrix still requires the normal exact-build
evidence chain before release.

A verified direction-preserving extension uses the fixed `1 entry / 1 cluster / 1 layout / 1 rendered candidate` repeat-exploration budget. Current on-use research and independent research review still apply. New visual language, changed layout archetype, candidate signature drift, missing/stale parent/approval/reuse/scope evidence, or a mode change restores the ordinary full budget. It never waives high-fidelity editable designs, executable interaction, complete new-state handoff, ten-lane fidelity, hard gates, independent design review, human selection, runtime capture authority, or human acceptance.

A scoped frozen design may authorize work only for its `delivery_targets`. `delivery_release_eligible` describes that exact scope; `product_release_eligible` and the compatibility field `release_eligible` remain false while any target is deferred. Activating a macOS extension cannot assert Windows, Linux, mobile, Web, or product-wide delivery.

## Required artifacts

A design run contains four distinct records:

1. **ContextProfile** — facts, hypotheses, evidence, constraints, audience traits, targets, inputs, brand/content shape, historical experience IDs, unknowns, and research questions.
2. **Style Catalog / Style Fit** — current observed candidates remain separate from project-specific fit, hard gates, trade-offs, rejections, and selection. An approved-direction extension may retain one signature-preserving direction but cannot reuse stale research as current evidence.
3. **DirectionLock** — hashes the context, taxonomy, live catalog/research, flow/tokens/project inputs, selected base pack, compatible influences, ExperienceTemplate, target mappings, forbidden patterns, degrees of implementation freedom, and explicit selection receipt.
4. **DesignPackage** — immutable visual, interaction, and handoff artifacts bound to the DirectionLock.

### Visual group

- editable high-fidelity source;
- rendered preview truth for every affected key surface and adjacent critical state;
- component/state board;
- representative target, viewport, theme, and localization mappings;
- actual or licensed placeholder assets with provenance.

Figma, Penpot, or Stitch references may satisfy the editable-source lane only when exact file/node/version identifiers and exports are recorded. The guaranteed tool-free fallback is editable high-fidelity SVG plus an isolated HTML/CSS/JS prototype outside production source—not a low-fidelity wireframe.

### Interaction group

- executable or clickable critical path;
- trigger, precondition, state mutation, feedback, focus transfer, and interruption/cancel behavior;
- keyboard, pointer, touch, controller, and assistive input where relevant;
- async/loading/error/retry/destructive/recovery paths;
- motion token, duration/curve intent, and reduced-motion alternative.

Video and motion traces supplement an executable state model; they do not replace it for a novel or material interaction.

### Handoff group

- DTCG-compatible semantic token delta and a human-readable `DESIGN.md` rationale;
- semantic component ID → design node → code component/props/state/token map for every target;
- responsive/adaptive and platform mapping;
- copy/state specification;
- accessibility and focus specification;
- asset hash/source/author/license/allowed-target manifest;
- acceptance matrix and evidence ownership;
- append-only deviation log.
- one `uios.fidelity-contract/v0.5` artifact that compiles every target-specific reference frame, component mapping, required cell, environment, comparison lane/assertion, pre-frozen tolerance, and release rule.
- a pinned user-approved attestation trust-root hash; it cannot be chosen or replaced by the implementation run.

## Review and freeze

The visual designer produces artifacts but cannot approve them. The user selects a direction. An isolated `$uios-design-review` verifies context evidence, catalog provenance/diversity, fit hard gates, anti-copy/license boundaries, artifact coverage, prototype traversability, handoff traceability, and hashes. A passing manifest-bound receipt plus the user's selection freezes the DirectionLock and permits activation.

`style-catalog.json` must not contain self-authored freshness claims. Each adopted source envelope must content-address and bind all three of: the actual live source bytes, the exact `uios.research/v0.2` grounded manifest containing that bundled-HTTP source, and the passing `uios.research-review/v0.2` receipt for that manifest. Publisher diversity is derived from canonical URL ownership rather than caller-chosen labels.

The executable prototype must bind every declared state and action to its actual markup using stable `data-uios-state` and `data-uios-action` identifiers. A detached action manifest, renamed text file, minimal SVG, fake image extension, placeholder prose, or an HTML file with no real control behavior does not satisfy delivery.

If context, taxonomy, catalog/research review, product/flow/token inputs, Style Fit, an artifact, or review receipt changes, the downstream lock becomes stale. Revalidate before implementation. Any deliberate implementation departure appends a proposed deviation with affected semantic IDs and reason, but that record is not a waiver: update the editable design, obtain user selection and independent design review, freeze a new package/fidelity contract, and register a new candidate before the changed behavior can pass.

## Round trip

After implementation, capture emergent runtime states into editable comparison frames where possible. The fidelity engine first compares the exact build against active target-specific references across visual, geometry, semantic, tokens, content, assets, interaction, motion, accessibility, and focus lanes. Approved changes can update and re-freeze the design package; unapproved code drift cannot silently become the new baseline.

Read `design-fidelity.md` for the executable contract, implementation-candidate binding, capture attestation, non-compensating comparisons, independent review, and human receipt requirements.

## Modes

- **Mechanical:** no new package; verify the affected state against the existing frozen contract.
- **Micro:** annotated editable high-fidelity before/after state plus interaction delta and focused review.
- **Standard:** all affected key surfaces, critical happy and recovery prototypes, component/state board, and full handoff.
- **Deep:** complete critical journeys, first-run/expert paths, representative offline/permission/destructive/failure states, and every structurally distinct target.
