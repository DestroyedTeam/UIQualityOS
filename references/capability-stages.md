# Capability-stage authorization

Use this only when a real framework/platform capability gap or unverified native reference blocks implementation of an otherwise reviewed design. It is not a reduced quality bar or an alternate release route. Keep product targets, shared-code impact, affected states and all ten fidelity lanes unchanged.

## Three distinct claims

1. **Design sufficiency:** semantics, focus, contrast, input/interaction, native mapping and intended behavior are specified and reviewable.
2. **Implementation-only authorization:** a selected, independently reviewed, frozen design may guide shared implementation and capability remediation. Unavailable native AT or unmeasured native fonts remain recorded as such.
3. **Runtime/release acceptance:** actual target behavior, exact native references/fonts, all non-compensating lanes, capture authority, independent verification and human acceptance have passed. Neither 1 nor 2 proves 3.

Do not turn a native bridge absence into an accessibility `pass`, use keyboard/contrast evidence as proof of a screen reader bridge, invent an adapter, label shared source isolated, or drop a product target. A reference rendered with local fallback fonts is **provisional for the affected target**, even if its pixels are internally consistent. A target-wide capability obligation conservatively affects every delivered cell on that target.

## Authoring and scope

Draft `select`, `sync` and `attach` may record unfinished observations; these commands do not authorize implementation. Ordinary `submit`, review and freeze still reject unresolved hard gates.

For a staged route, preserve the original draft first:

```text
design_delivery.py clone-draft <repo> --from-run <old-draft> --new-run <new-draft>
```

This copies the authoring run, preserves the original tree, changes document run IDs, clears only copied receipts and synchronizes structural bindings. It does not regenerate embedded prototype/fidelity IDs or bless stale research. Rebind those in the new authoring run; existing frozen runs cannot be cloned through this command. No consumer run is automatically migrated by a plugin update.

Authoring dependency symlinks (for example `authoring/.../node_modules/.bin`) are copied as links without following them; the preservation digest records link text, not external target contents. CAS, receipts and other authoritative inputs still reject symlinks. A copied dependency link is not release evidence.

In the new run, opt into `uios.style-fit/v0.5` and add `capability_stage` following `schemas/capability-stage.schema.json`:

- `scope=implementation_only`, `release_policy=blocked_until_new_reviewed_design`.
- `project_targets` exactly preserves ContextProfile targets; `implementation_targets` exactly preserves the audited current delivery scope. The shared-impact/all-target rule is unchanged.
- Keep existing `hard_gates` honest. A gate explained by an `unsupported` runtime obligation stays `fail`; exclusively `unverified` obligations keep it `unknown`. Do not relabel these `pass` or `not_applicable`.
- `design_assessments` supplies one separately evidenced design-side `pass` for each unresolved eligible gate across every implementation target. It cannot waive a design defect. During full package validation the evidence hashes must reference the actual target-scoped artifacts: accessibility → `accessibility_spec` + `focus_input_spec`; platform-native → `platform_mapping`; performance → `acceptance_spec` + `motion_spec`.
- `runtime_obligations` names each exact target, gate, gap kind (`framework_capability`, `runtime_validation`, `reference_fallback`), `unsupported`/`unverified` status, stack/version, current primary-source URL, observation time, substantive description, owner, remediation and concrete independent verification procedure. Import evidence with `cas-import`; each `evidence_refs` entry uses the returned run CAS ref. Keep version applicability and observed runtime evidence distinct from the vendor's general support claim.
- `reference_fallback` must remain `platform_native/unverified`; the intended native font specification and the actually used fallback bytes must be documented separately in the target platform mapping. Do not claim the fallback's hash is the target-native font hash.
- Only runtime facets of accessibility, platform-native feasibility and performance can be staged. Licensing and safety/trust must already pass normally. Current research, design selection, complete visual/interaction/handoff artifacts, state coverage and fidelity assertions remain mandatory.

Validate the new run. A valid staged plan removes only the **runtime-capability-before-coding deadlock**; unresolved prototype, content, accessibility design or package failures still block submission. A plan alone does not establish that the evidence is meaningful: the independent reviewer must inspect the actual primary sources, all design-assessment artifacts and the proposed remediation boundaries.

## Review, freeze and implementation

After the designer submits, the independent reviewer must explicitly acknowledge the scope and exact computed `capability_stage_sha256` reported by `validate --json`:

```text
design_delivery.py review-receipt <repo> --run <run> \
  --reviewer independent-agent:<id> --reviewer-kind independent_ai --verdict pass \
  --scope implementation_only --capability-stage-sha256 <inspected-stage-hash> \
  --finding <design-sufficiency-and-unresolved-obligations>
```

The emitted `uios.design-review/v0.5` receipt says **implementation_only**, not release pass. A legacy/full-handoff receipt, missing hash acknowledgement, same-identity reviewer or changed evidence cannot freeze this design. Use the normal `verify-review → freeze → activate` design flow; design activation is not runtime activation or release.

`fidelity.py implementation-plan` then derives `uios.implementation-plan/v0.7` for staged runs. The plan embeds the full capability stage, protects every CAS evidence file, and annotates each work order with its obligation IDs and `approved_target_reference` or `provisional` reference status. All delivered cells and all ten lanes remain in the plan. Exact design/code tracing still applies; a provisional font reference cannot establish final typography parity. Legacy fully ready designs retain v0.5.1 plan bytes and their existing candidate bindings.

Report `implementation_scope=implementation_only`, the exact obligation list, and false release eligibility. Shared implementation may proceed against this reviewed plan, including building bridges and obtaining real target fonts. This is not permission to replace the user's installed app or publish builds without the usual separate acceptance/authorization.

## Closure stays non-compensating

### Approved staged-to-staged extensions (v0.10.4)

An `implementation_only` frozen parent may supply an already approved direction
for another **implementation-only** extension. This fixes the former mismatch
where `migrate-extension` created a draft that `select` then rejected solely for
having a staged parent. It does not close any capability obligation.

Use an ordinary new mutable draft as `--from-run`, the actual reviewed frozen
stage as `--parent-run`, and the existing `migrate-extension` command with exact
current human approval evidence and `uios.extension-scope/v0.1`. Do not feed a
frozen run to `clone-draft`, or reuse an already migrated extension as the source.
The migration adds the parent's complete stage, its CAS evidence and original
unresolved gate records to the **new** draft when no stage was authored there.
If the source already has a stage, incompatible or missing inherited debt rejects
before creating the destination; it is never silently replaced.

Required invariants:

- Preserve exact product target order, current delivery targets, and previously
  deferred targets **and reasons**. This route cannot newly defer away debt.
  A parent already scoped to Windows may retain Windows delivery with macOS/Linux
  deferred. A parent delivering all targets cannot narrow itself by this patch.
- Keep every original runtime obligation byte-equivalent as structured data,
  including its status, target, owner, time and CAS references; new obligations
  may be added. Keep original unresolved hard-gate observations. New design-side
  assessments must be refreshed against the actual changed artifacts.
- Keep **delta** and **inherited total** separate. In the scope input, declare
  only changed/new cells; do not repeat unchanged parent states to preserve debt.
  v0.2 extensions derive package coverage as parent cells union delta and copy
  exact unchanged attachments/CAS. The successor contract must cover that total.
  A target-isolated Windows delta does not require pretending macOS/Linux changed;
  the existing delivery targets, parent cells and obligations still remain.
- Final package validation retains the exact parent trust root/release policy,
  comparison policies, every parent target/surface/state/environment cell and all
  its required lanes. New states may be added; only explicitly changed cells may
  receive new approved references/assertions. Unchanged cells retain exact truth.
  New run/context/artifact-set bindings must be recomputed, not copied from the
  parent; this changes no root, threshold or release requirement. Never modify the
  frozen parent or rescale observations. Glyph-space and shell-hit-rectangle
  references remain distinct.
- Current scope approval, unchanged direction signature, research, changed-state
  UI/prototype/handoff artifacts, explicit selection, new independent design
  review with `--scope implementation_only` and exact stage hash remain required.
  The reduced budget only avoids re-exploring an already selected visual language.

`sync`, `attach` and `select` perform inheritance/authoring checks; they can run
before the new fidelity contract is attached. `validate`, `submit`, review and
freeze additionally enforce the complete contract lineage. Neither migration nor
selection grants implementation authorization; both delivery and product release
remain false after a staged freeze. This is not a debt-free closure route.

A separately user-authorized, reversible local trial can proceed without closing formal obligations: use `macos-local-trials.md`. Keep the trial's actual build/install/capture records separate, and disclose deviations rather than calling it accepted parity or product release.

The comparator retains raw observations for diagnosis, but an unresolved native obligation forces its affected lane(s) to unsupported/unverified. Reference fallbacks block visual, geometry, token and asset parity. No all-pass adapter payload, unrelated target's pass, human override, average score or functioning keyboard can compensate. Both delivery and product release remain false independently of the OS capture broker blocker.

A frozen stage never auto-closes. Resolve its obligations with actual target evidence, re-render/review native reference differences, obtain selection for material changes, and freeze a new complete design plus new implementation candidate. Do not change frozen hashes, broaden pixel tolerances, delete obligations in place, or use a staged parent for reduced-budget inheritance to erase its debt. Until capability closure is explicitly reviewed, that parent cannot authorize a debt-free reduced-budget extension. Release still requires the full normal runtime evidence chain.

For the guarded v0.9 route, read `authority-closure.md` and use
`capability_closure.py begin → prepare-review → attach-receipt`. It preserves the
frozen staged parent, creates an unauthorized successor with all obligations
still present, requires root-enrolled independent resolution of every obligation,
and then requires the ordinary complete new design selection/review/freeze.
Dropping cells/lanes, changing comparison policies, switching a cell's policy or
self-approving the closure is rejected. This route supplies neither missing native
capabilities nor formal capture authority; real target evidence must precede closure.
