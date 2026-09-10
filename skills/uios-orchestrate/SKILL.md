---
name: uios-orchestrate
description: Orchestrate a fast, evidence-based UI Quality OS workflow for new interfaces, UI redesigns, UX improvements, cross-platform products, design-system work, frontend/native implementation, or any request where Codex must make an app or page coherent, attractive, accessible, and easy to use rather than merely functional.
---

# Orchestrate UI Quality OS

Use one shared product kernel with composable native profiles. Never create separate product meanings for Web, iOS, macOS, Android, Windows, or Linux.

## Start

1. Read `../../references/kernel.md`, `../../references/workflow.md`, and, for material style or design work, `../../references/style-intelligence.md`, `../../references/design-delivery.md`, and `../../references/design-fidelity.md`.
2. Inspect the real product, runtime, component system, target platforms, and user task before proposing design.
3. After product class, targets, flow, and state are known, invoke `$uios-feedback` for a bounded relevant query. Present it only as `Historical Local Experience — NOT current research`; if the store is absent/unavailable, continue and report `memory_unavailable`.
4. Classify the smallest route before creating artifacts.
5. If `.ui-os/project.json` exists, validate it. If absent, initialize it only for Standard/Deep or another material design change; do not scaffold UI OS for a mechanical repair.

Choose the smallest route that fits:

- **Mechanical:** one known property/token/alignment/clipping fix; no new UI, copy, state, action, motion, component structure, or product meaning.
- **Micro:** one reversible component/surface polish decision inside a frozen design language; no flow/state meaning change.
- **Standard:** a new page, new motion/interaction, multi-component or multi-state style change, systemic token change, or change spanning targets.
- **Deep:** a new visual language, major IA/task-flow change, novel cross-platform interaction, or high-cost rollout.

If the request is a mechanical repair inside a frozen contract—such as correcting a known alignment, clipping, or token misuse—skip research and new design exploration. Implement against the existing contract and verify the affected runtime state. Specific routing rules here override the generic full workflow.

## Route work

- Invoke `$uios-research` before `$uios-design` for any material visual, motion, interaction, onboarding, iconography, component, or current-pattern decision. Research at task time; do not treat a scheduled snapshot or model memory as current evidence.
- Initialize the research run before delegation and preserve the emitted `context_sha256` and `protected_snapshot_sha256` outside the research agent's context. Invoke `$uios-research-review` in isolation with those original hashes; it must issue a manifest-bound review receipt. Revalidate that receipt immediately before delegation to `$uios-design`; only an unchanged `pass` may feed design.
- For material visual/style work, require a run-scoped Style Catalog grounded in current evidence; the packaged StylePacks are abstract starting vocabulary, not a current answer.
- Invoke `$uios-design` before material visual or information-architecture changes. It must resolve the current ContextProfile and deliver editable high-fidelity visual, executable interaction, and implementation handoff artifacts—not prose alone.
- When the request extends a direction the user already approved, do not merely say “reuse B” and do not mutate the old draft. Verify the parent frozen run, capture the current approval verbatim, declare product targets versus current delivery/deferred targets and affected cells in `uios.extension-scope/v0.1`, then use `design_delivery.py migrate-extension`. Only a valid `approved_direction_extension` may retain one direction under the fixed 1/1/1/1 repeat-exploration budget. New visual language/layout, shared cross-target impact, stale hashes, or missing approval/reuse evidence restores full exploration and target coverage.
- Require explicit user direction selection, then invoke `$uios-design-review` in isolation. Invoke `$uios-implement` only after the exact DirectionLock, DesignPackage, and `uios.fidelity-contract/v0.5` have a passing manifest-bound review receipt and are active in the project contract.
- If native capability gaps or target-font fallbacks create a pre-coding deadlock, read `../../references/capability-stages.md`. A separately evidenced, independently reviewed `implementation_only` capability stage may authorize shared implementation; retain original unknown/fail observations, every delivery target/cell/lane, and explicit unresolved obligations. It never authorizes runtime parity or release.
- A staged frozen parent may support an approved **staged-to-staged** direction extension without repeating unrelated directions. Use the guarded migration in `capability-stages.md`: retain every original obligation/CAS/raw gate, existing delivery/deferred scope, exact root/policies and parent cells/lanes. `affected_matrix` is delta only; v0.2 migration derives package/fidelity **total = inherited parent union delta** and copies unchanged attachments exactly. Rebind successor context/artifact hashes, never roots or unchanged assertions. New independent implementation-only design review is mandatory; never use inheritance to close debt or claim release.
- At design-to-code handoff, derive the immutable `implementation-plan` work orders, open the approved visual/prototype artifacts, and bind every implementation candidate to that plan and complete design asset root. Follow `../../references/implementation-loop.md`; no plan or a changed baseline means implementation must stop, not reinterpret the design.
- When production enrollment/native evidence or frozen capability debt blocks delivery, use `../../references/authority-closure.md`. Provision only explicitly authorized owner-run facilities; v0.9 Windows tools are cross-compiled raw-observation/signing components, not a validated all-lane release broker. A new root or resolved stage requires a new reviewed design, never editing old frozen evidence.
- For Windows shell UIA, Compose JAB, native environment/font inventory, compiled JVM declarations or direct raw pixel comparison, use `../../references/windows-native-evidence.md`. Its windowless probe is read-only and provisional. For GDI first-frame staleness and native output-present timestamps, use the distinct v0.13 candidate in `../../references/windows-presentation.md`: retain first/pointer/timeout evidence and never equate output updates or foreground identity with current product paint. Do not mistake acquisition for lane acceptance or ask the owner to install a root as a substitute for missing native producers.
- For exact-package Windows native qualification or passive foreground/focus/system-color acquisition, use `../../references/windows-qualification.md`. Run only explicit serial normal-user cases; preserve raw outputs and reason-specific negatives. `raw_case_behavior_matched` is not independent qualification, AT task acceptance, all-lane broker readiness or release.
- For bounded JAB text/selection or virtual-focus endpoints, dense native frame acquisition, runtime prerequisite discovery, or the pinned ten-lane raw coordinator API, read `../../references/windows-measurement-broker.md`. Keep missing producers explicit; this executable interface is not the protected release broker, and an older binary's native qualification never transfers to a new candidate.
- For passive JAB callbacks, sampled virtual focus or provider-reported text-position fonts/rectangles, use the isolated v0.14 profile in `../../references/windows-jab-trace.md`. Preserve pending native calls, original failures and unresolved lifecycle/physical-font/glyph/paint/AT boundaries. This profile captures no pixels and cannot qualify a release lane or replace renderer instrumentation.
- After implementation, require an immutable implementation candidate, attested captures for the exact fidelity cell matrix, and machine-computed parity before invoking `$uios-verify` in an isolated agent. Mechanical/Micro work uses a focused runtime regression against the approved contract and must not claim broader UI verification.
- Invoke `$uios-refresh` only for a requested/current-standards refresh.
- Invoke `$uios-feedback` immediately for explicit user feedback, and after verification/reporting for evidence-bound reusable findings or independently verified outcomes. The experience curator—not the verifier—writes the ledger.
- Re-run `$uios-research` only when a selected direction changes the research questions, task, target, framework, or material state—not during ordinary comparison of already researched variants. Reuse only when its task-context hash and live provenance still match.

When delegation is unavailable, preserve the same role boundaries in separate passes and explicitly leave `verifier_status` pending; do not simulate independence.

## Required behavior

- Produce a delete/merge list before adding UI; skip it for a non-additive mechanical repair.
- Keep one main navigation and one primary action per task surface.
- Scope status and recovery to the affected surface/control.
- Generate/review full flows when navigation, state progression, or multiple surfaces are in scope; use a focused affected-state check for Mechanical/Micro work.
- Reuse native controls and the project's component library.
- Keep Figma, ImageGen, Stitch, Mobbin, and other MCPs optional inputs, not authorities.
- If no external design tool exists, use high-fidelity editable SVG plus an isolated executable HTML/CSS/JS prototype; do not downgrade material work to low-fidelity wireframes.
- Keep volatile pattern intelligence in a run-scoped research brief. Never let a trend search silently rewrite the stable kernel, product tokens, or approved baseline.
- Refresh volatile style intelligence on material use and source/platform/tool change; use schedules only as a backstop. Stable StylePacks/taxonomy still require `$uios-refresh`, regression, user approval, versioning, and rollback.
- Keep recalled experience IDs separate from research source IDs. Historical experience may shape questions, preference constraints, risk hypotheses, and acceptance checks; it cannot satisfy freshness, authority, release, or human-task gates.
- Do not record an implementing agent's unaided aesthetic self-assessment as cross-project experience. Preserve raw user statements, contradictions, and failed outcomes rather than rewriting history.
- Keep machine, independent AI, and human/task verdicts separate.
- Never call schema validity, a green build, or a visual diff proof of usability.
- Never call a frozen handoff an implementation candidate. Do not accept self-reported verdict/status fields, source inspection, or “looks similar” as fidelity evidence. Required cells and visual/geometry/semantic/token/content/asset/interaction/motion/accessibility/focus lanes are non-compensating.
- Never equate `comparison_passed` with `machine_parity_passed`: release also requires `release_authoritative=true` from a target OS capture broker. When that broker is unavailable, report the exact provisional stage and remain blocked.
- For a user-requested reversible local development installation, use `../../references/macos-local-trials.md`. Provision native OS acquisition and bind real build/install/backup files; label the result local-only. Do not loop-block that separately authorized trial on formal signing infrastructure or invent a trust root. The product owner owns installation; UIOS records/captures without changing frozen evidence or formal release gates.
- Require the actual design/runtime comparison report (`ui_os.py fidelity-check <repo> --run <run-id> --json`) when reviewing delivery, including a not-yet-active run. The HTML gallery is diagnostics, not an approval receipt. No captures means “not demonstrated”, not “looks close enough”.
- Treat any unexplained design drift as release-blocking. A proposed deviation must round-trip through editable design, user selection, independent design review, a new freeze, and a new implementation candidate; never update the baseline from runtime automatically.
- Require the consuming publish path to honor a pinned verifier's nonzero `release-check` result. Until rejection is demonstrated in that real path, report `delivery_gate_integration=pending`; skill installation alone is not enforced CI or a guarantee of 1:1 execution.
- Never equate project targets with the current delivery scope or delta targets. A v0.2 extension must verify the complete inherited-plus-delta matrix for all delivery targets, explicitly defer other product targets, and report only `delivery_release_eligible`; product-wide `release_eligible` remains false while any target is deferred. Target-isolated changes do not erase unchanged targets or runtime debt.

When `.ui-os/project.json` exists, finish with `python3 ../../scripts/ui_os.py release-check <repo>` and `report <repo>`. Report the exact readiness stage—contract, direction, package, handoff, implementation authorization/binding, parity evidence/machine pass, independent fidelity verification, human acceptance, or release eligibility—rather than a broad candidate label. Otherwise report the focused Mechanical/Micro verification inline. Then append only eligible explicit feedback, evidence-bound findings, or verified outcomes through `$uios-feedback`; never infer a policy promotion. Always state what is verified, pending, blocked, learned locally, or unavailable.
