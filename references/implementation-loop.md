# Frozen design → implementation loop

Use this after design selection/review/freeze, not as another style exploration phase. Approved design is the implementation source of truth. This loop applies equally to websites, native apps and other surfaces supported by a target adapter.

## 1. Generate exact work orders before editing

If native capabilities or target-font references remain unresolved, first complete the staged design procedure in `capability-stages.md`. Its v0.7 plan includes evidence-bound remediation obligations and provisional-reference annotations; it authorizes implementation, not native parity, installation or release. Fully ready legacy designs retain identical v0.5.1 plan bytes.

```text
fidelity.py implementation-plan <repo> --run <new-run-id> --json
```

The command validates the active reviewed design, then writes `contract.json` and `implementation-plan.json` under `.ui-os/fidelity/runs/<run-id>/`. Existing files are checked, never regenerated to hide drift. It projects **all** contract cells, not a caller-selected subset. Each order includes:

- exact target/surface/state, criticality and measured-environment requirements;
- approved reference ID, repo-relative CAS path, bytes/hash and dimensions via the pinned environment;
- semantic component → design node → code symbol → runtime locator;
- exact assertions, comparison policy, and applicable interaction/handoff artifacts;
- an individual order hash; the plan also binds DirectionLock, selection/Style Fit, package, review and the aggregate protected design-file root.

Resolve repo-relative artifact paths against the CLI's absolute `repository` field. Open the reference images, actual icons/assets and interaction prototype before coding. Derive layout and tokens from the handoff, not by guessing from a screenshot alone. If a required value/state/asset is not designed, return that gap to design; do not fill it with a new unapproved aesthetic.

Supporting artifacts are selected by target/surface/state intersection and retain their full target/surface/state/**flow** annotations. Inspect those annotations and the frozen prototype: a cell is not a newly invented flow graph, and listing a shared handoff does not prove that every flow was executed.

Preparing a plan does not need a working runtime capture broker and does not create one. The approved contract still pins its trust-root hash. `init`, registration, capture, verification and activation retain their independent runtime trust checks. A complete plan proves only a deterministic binding, not that the agent saw the images or produced a conforming UI.

## 2. Implement and compare a vertical slice early

Choose a representative flow with its non-happy state, not just the easiest blank page. Check the plan before editing:

```text
fidelity.py implementation-plan <repo> --run <run-id> --check --json
```

Use exact approved fonts, spacing, radii, colors, copy, asset bytes, hierarchy and motion/input behavior. Framework internals may change within the lock's implementation freedoms; visible design or behavior cannot. Native adaptations are those already approved for that target, not a license to invent a different interface.

Register the exact source/build candidate, capture deterministic states and run the comparator. Use the slice to discover errors before copying them to every page. Continue to the full required matrix; a pilot/one-target result cannot authorize another platform or an untested state.

## 3. Inspect concrete differences and repair code

```text
ui_os.py fidelity-check <repo> --run <run-id> --json
# Equivalent:
fidelity.py drift-report <repo> --run <run-id> --json
```

These commands recompute evidence rather than trust saved verdicts. They emit an HTML/JSON report under the run's evidence-hash-specific `diagnostics/` folder:

- approved reference / adapter capture / derived difference image;
- changed-pixel count, physical bounding box and hashes;
- failing target, surface, state and lane;
- bounded JSON Pointer differences including expected/observed values;
- missing, unsupported, stale and authority blockers without converting any to pass.

`unapproved_deviations` now lists measured failing cell/lane pairs. Its being
empty is not proof of no drift when `comparison_deviations_evaluated` is false
or absent; that flag describes comparator-input coverage, not runtime authority.

Pink difference pixels mean changed; gray means a **previously frozen** comparison mask. Dimension mismatch is reported, never rescaled away. Diagnostic images are derived review aids, not trusted runtime captures or signed approvals. The gallery labels adapter-selected images provisional.

Repair implementation and rebuild. A registered candidate cannot be overwritten: keep it and its evidence, prepare a new run against the same approved design, and register the new build. Never edit the plan, reference, mask, tolerance, policy, test expectation or evidence to obtain green. If repeated repairs do not reduce the same measured discrepancy, inspect the raw pair and revise the diagnosis rather than cycling cosmetic guesses. Report unchanged missing-adapter/authority prerequisites as blocked; do not keep rebuilding for an infrastructure absence.

## 4. Completion is non-compensating

100% means every required cell and every required assertion passes, no unexplained deviation, plus the unchanged-root independent/human release gates. It is not a mean visual score. Same-environment exact mode uses zero tolerances. Any justified renderer/font tolerance must be selected and frozen **before** coding; it is not literal byte-for-byte equality and must not be described that way.

Do not conflate these states:

| Result | Permitted claim |
| --- | --- |
| Plan generated | Approved design mapped to implementation work |
| Candidate registered | These exact source/build bytes were bound |
| Comparison passed, authority absent | Provisional adapter inputs match the contract; runtime delivery is unverified |
| Missing/failed cell or lane | Implementation is not conformant or not demonstrated |
| Full release chain passed | Exact candidate accepted within the frozen contract and environment |

UIOS currently ships no release-authoritative OS capture broker. Therefore its present adapters cannot establish the final release state. This update improves implementation discipline and repair evidence; it does not silently remove that blocker or guarantee that an agent outside this workflow cannot ignore it.

## Existing-run upgrade

The design/fidelity contract stays `v0.5`. New plans and candidate records use `v0.5.1`; old records remain on disk. Old candidates without a plan/design-root binding must use a **new run ID** and be recaptured/reviewed, not relabeled or retroactively approved. A planless run containing a candidate or captures cannot be backfilled. For an untouched run, `init` also prepares the plan for CLI compatibility; the skill requires the explicit pre-coding plan step.

This loop does not decide exploration budgets, invent approvals, narrow project targets, or automatically modify any product. When design delivery supplies a verified approved-direction extension, the plan covers only its audited changed/new cell matrix and resolves unchanged direction evidence through the frozen parent. Deferred targets remain outside the current candidate and can never be inferred as product-wide release eligibility.
