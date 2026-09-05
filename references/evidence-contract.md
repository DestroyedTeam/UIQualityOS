# Evidence and gate contract v0.5

For material v0.5 work, runtime evidence binds the active design hashes plus `fidelity_contract_sha256`, `implementation_candidate_sha256`, `fidelity_evidence_sha256`, `fidelity_review_sha256`, and, when required, `fidelity_human_sha256`. A green runtime run against a different design, source tree, build, environment, comparator, or capture root is not evidence for the approved direction.

## Three verdict lanes

### Machine

Deterministic facts may hard-fail:

- required matrix cells and artifacts are present and current;
- builds, launches, fixtures, and captures complete;
- expected semantic IDs are unique and expose the required role/action;
- the primary action is visible, or a disabled action has an adjacent reason and recovery;
- critical controls are keyboard/focus reachable without traps;
- required platform accessibility scanners have no unresolved critical finding;
- protected content is not clipped, overlapped, or unreachable;
- state parity exists across declared targets;
- evidence hashes and waivers are valid.

Pixel diffs may hard-fail only against a human-approved, environment-bound baseline. For material work, the machine lane additionally requires the exact fidelity-contract cell set and all ten non-compensating lanes described in `design-fidelity.md`. Missing/unsupported is failure, not pending or pass. One failed release-blocking assertion blocks release; metrics are never averaged into a substitute score.

Keep `comparison_passed` separate from `release_authoritative`. The former says the supplied runtime facts match the approved references; the latter says an independent target OS broker proved those facts came from the exact registered process/window/device/browser. `machine_parity_passed` requires both. Current v0.5 adapters are provisional, so a visually exact comparison still cannot activate or release.

### Independent AI review

AI may report hierarchy, clutter, affordance, plain language, platform fidelity, decorative noise, and cross-screen consistency. It MUST cite artifact IDs, semantic IDs, and regions. It cannot change a machine verdict, baseline, waiver, test, rubric, or product contract.

### Human/task evidence

For material task-flow changes, record participant class, task, success, false success, time, wrong turns, help, confidence, accessibility technology when relevant, recording hash, moderator note, and reviewer identity. AI cannot manufacture or sign this evidence.

## Integrity

- Bind evidence to product revision, contract hash, matrix hash, policy hash, build hash, runner, and tool versions.
- Bind adapter, implementer, independent reviewer, and human signatures to the fidelity contract’s pre-frozen public trust-root hash. Test-only/untrusted identities never satisfy release.
- Store artifact paths relative to the evidence root and reject path traversal.
- Record commands as argv arrays and redact secrets.
- A waiver requires rule, exact scope, owner, issue/reference, reason, and expiry.
- Keep original failure facts even when a waiver permits release.
- Baseline acceptance is a separate reviewed action; normal implementation and verification runs cannot call it.

## State matrix

Use:

```text
critical state x target x size class x theme x locale x text scale
x input mode x relevant accessibility preference
```

Fully cover critical, destructive, failure, and required recovery states. Use risk-driven pairwise coverage for lower-risk combinations; never optimize away explicit `must_include` cases.

## Release eligibility

- Exact required cell coverage: 100%, with no duplicate, missing, unsupported, stale, or unbound cell.
- Machine parity: all required visual/geometry/semantic/token/content/asset/interaction/motion/accessibility/focus assertions pass.
- Independent fidelity-review receipt: valid and bound to the unchanged candidate/evidence roots.
- High-severity AI findings: resolved or independently dispositioned.
- Required human/task acceptance: fresh, passed, and bound to the same candidate/evidence roots.
- No stale contract, policy, build, or baseline.

Visual regression protects an approved baseline from drift; it does not prove that the baseline is good.

Design fidelity is broader than pixel or token parity, but visual parity is still a mandatory independent lane. Compare semantic hierarchy, action identity, state and recovery behavior, target-native references, content priority, component/token roles, focus/input, accessibility, and motion/reduced-motion. Cross-target geometry may differ only because each target has its own approved reference and pre-frozen profile; unexplained drift cannot be dispositioned by the implementer and blocks release.
