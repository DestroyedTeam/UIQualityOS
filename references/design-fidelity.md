# Executable design fidelity contract v0.5

An approved design is the release truth, not inspiration. For material work, implementation may begin only from a frozen, machine-readable fidelity contract and may ship only when the exact candidate build proves every required contract cell. A source-code review, green build, self-authored checklist, or visually similar screenshot is not conformance.

## What “100%” means

UIOS uses **100% contract conformance**, not an averaged resemblance score:

- 100% of required target × surface × state × environment cells are captured;
- 100% of release-blocking assertions pass in every required lane;
- zero missing, unsupported, stale, duplicate, or unbound required cells;
- zero unexplained or unapproved deviations;
- machine evidence, independent review, and human acceptance bind the same DirectionLock, DesignPackage, fidelity contract, implementation candidate, build, matrix, and capture root.

The lanes are non-compensating: visual similarity cannot hide a missing action; accessibility cannot be traded for token parity; an average score cannot waive one broken state.

For a verified approved-direction extension, “100%” applies to 100% of the audited `delivery_targets × affected surfaces × changed/new states` matrix, not to omitted product targets. `context.targets` still records the whole supported product. Deferred targets are explicitly unverified, `release_eligible` remains product-wide and false, and only `delivery_release_eligible` may describe the narrower completed scope. A shared-impact delta cannot use a target subset.

“1:1” does not mean comparing an Android render byte-for-byte with a macOS frame. Each structurally distinct target has its own approved reference frame and native profile. Under one pinned target environment, exact mode may require zero changed pixels. Where renderer/font anti-aliasing is known to vary, the design owner must freeze a narrow per-property tolerance before implementation. Global fuzzy thresholds, post-failure masks, and automatic baseline updates are forbidden.

## Fidelity contract

An `implementation_only` capability stage does not alter this contract's required lanes, target matrix or tolerances. See `capability-stages.md`: unavailable native capabilities and fallback-font references are carried into work orders and remain non-compensating release blockers even if raw comparisons match. Resolve them through real target evidence and a newly reviewed design, never by changing the frozen obligation list in place.

The DesignPackage contains exactly one `fidelity_contract` handoff artifact using `uios.fidelity-contract/v0.5`. It binds:

- immutable design run and target-specific reference artifacts;
- pinned environments: target, viewport/window, scale, theme, locale, text scale, input, accessibility preferences, renderer, and font set;
- semantic component IDs, design nodes, variants, runtime locators, and expected code symbols for every target;
- the exact required cell matrix;
- assertions for visual pixels, geometry, semantic hierarchy, tokens, content, assets, interaction, motion, accessibility, and focus;
- pre-approved per-cell comparison policy and release policy.

Every Standard/Deep cell is release-blocking and requires all ten lanes. The flattened DesignPackage target/state matrix must equal the fidelity-contract matrix. For a v0.2 approved-direction extension this is the independently checked **inherited parent union delta total**, not `affected_matrix` alone. Unchanged cells retain exact parent references/assertions; copied design files do not prove runtime acceptance. Legacy frozen v0.1 extensions retain delta-only coverage. A generic frame cannot stand in for multiple targets or states.

## Implementation candidate

First derive immutable per-cell work orders with `implementation-plan`; read
`implementation-loop.md` for the pre-coding checks, exact asset reuse, repair
cycle and diagnostic report. The plan binds the complete approved design-file
root, not just a summary or an implementer-authored checklist.

The implementer registers an immutable candidate before capture. New candidate
records use `uios.implementation-candidate/v0.5.1` and bind the plan hash and
complete design asset root along with the active design/fidelity hashes to:

- source revision and clean/dirty state;
- source-tree digest;
- target build artifacts and their SHA-256 values;
- application/package identifiers;
- adapter identities and versions;
- a root-attested implementer identity.

The implementing agent cannot change the design, comparison policy, reference, verifier, or baseline. A deliberate design departure stops implementation: create a proposed deviation, round-trip it into editable design, obtain user selection and independent design review, freeze a new package/contract, then register a new candidate. A deviation log is an audit trail, not permission to ignore the current contract.

Registration refuses to replace an existing candidate. Changed source/build
bytes require a new run ID and fresh captures/review. Registration, capture
and verification recompute the plan projection and protected design-file root;
even a newly issued design lock/review with unchanged fidelity bytes invalidates
an older plan. Historical planless candidates cannot be retrofitted silently.

## Runtime capture and comparison

For a separately authorized reversible local installation before formal release, use [macOS native acquisition and local trials](macos-local-trials.md). That lane has an installed independent OS collector and real file-bound install records, but no formal release authority. It never changes the following formal pipeline or a frozen baseline.

For every required cell, launch the exact registered build with a deterministic fixture and collect an attested capture bundle from a conforming target adapter. The bundle binds the cell/environment, build hash, app/process launch nonce, adapter/capabilities, screenshot, semantic tree, token/content/asset facts, focus path, interaction trace, motion trace, and accessibility audit. Artifacts are content-addressed. Adapter evidence can prove comparison inputs, but only an independent OS capture broker can make that evidence release-authoritative.

The fidelity contract freezes the SHA-256 of a user-approved public trust root before implementation. Production adapter, implementer, reviewer, and human identities must chain to that unchanged root. Their signing keys live outside the product, plugin, and Codex-readable workspace. Test-only HMAC identities work only under an isolated test data root and can never make a production run release-eligible. The core’s local HMAC protects CAS integrity only; it is not release authority.

`capture` executes an enrolled adapter’s fixed argv template itself with a fresh cell/build/environment/process challenge. It never imports a caller-authored capture bundle. A conforming production adapter or OS broker must bind the target process/package/browser/device and capture source, report the measured environment (including renderer, font hash, viewport/scale and capture FPS), uniquely resolve current-cell locators and compiled/indexed code-symbol receipts, and sign the whole response. A product-local script, arbitrary screenshot path, generic untrusted adapter, dead/mismatched process, or missing target verifier is unsupported and release-blocking.

The fidelity engine—not the implementer—computes each lane:

1. **visual** — decode and compare actual image pixels to the cell’s approved rendered reference;
2. **geometry** — compare normalized bounds and ordering;
3. **semantic** — compare required IDs, roles, hierarchy, state, visibility, enabled state, and actions;
4. **tokens** — compare semantic roles and resolved values required by the contract;
5. **content** — compare required copy, labels, and priority;
6. **assets** — compare approved icon/artwork/font/asset hashes or roles;
7. **interaction** — replay required triggers, state changes, feedback, recovery, and interruption;
8. **motion** — compare named transitions, duration/frame bounds, interruption, and reduced-motion alternatives;
9. **accessibility** — require the platform audit and contract assertions with zero unresolved critical issue;
10. **focus** — compare reachability, order, restoration, and absence of traps.

Missing adapter capability is `unsupported` and blocks a required cell. Unsupported is never pass. A result is reproducible by cell ID and records the comparator version and measured metrics.

## Independent and human gates

Machine parity passing is necessary but not sufficient. An isolated verifier re-runs evidence validation, inspects representative raw reference/runtime pairs and traces, and issues a manifest-bound review receipt. It cannot edit source, design, evidence, thresholds, masks, tests, or verdicts.

When the release policy requires human acceptance, the user reviews the exact candidate build/evidence and signs a receipt bound to the same roots. Human acceptance cannot be represented by a manually edited project status string.

Reviewer and human key IDs must differ from the root-attested implementer and from each other. Human acceptance additionally carries a signed user-presence challenge supplied by the external signing broker; changing an identity label does not establish independence.

The release chain is:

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

Only `release_eligible` may be described as implemented and accepted. `implementation_authorized` means coding may start; it is not an implementation candidate and not verification.

## Target adapters

All adapters implement the same capture protocol and normalized facts; they do not decide pass/fail or own tolerances.

- Web: Playwright screenshots, ARIA snapshots, deterministic viewport/theme/locale/clock, interaction traces, and an accessibility scanner.
- Apple: XCUITest launch fixtures, screenshots/element snapshots, focus/input traces, and accessibility audit.
- Android: Compose/View semantics, device screenshots, deterministic test clock/fixtures, interaction and accessibility evidence.
- Windows: UI Automation/WinApp inspection and, where required by the framework, Java Access Bridge; screenshots, invoke/focus traces, screen-reader task evidence. Explorer-owned tray UIA and app-owned Compose JAB are separate provenance claims; see `authority-closure.md`.
- Qt/Linux: QTest/QAccessible plus window capture or Squish visual/interaction verification.

An adapter may be implemented later, but a required release cell cannot silently skip until it exists.

The current reference implementation ships **no complete all-lane**
release-authoritative OS capture broker yet. Existing macOS and generic adapter
policies can produce provisional, signed comparison evidence, but an adapter
still selects its screenshot input; therefore `release_authoritative` and
`machine_parity_passed` remain false and `activate` fails without writing an
active binding. Web, Windows, Linux, Android, iOS, and macOS each need a trusted
process/window/device/browser capture broker before release can succeed. Do
not describe protocol support or `comparison_passed` as production runtime
attestation support. v0.9 adds public authority setup, protected Windows owner
signing and raw native observation components; these are cross-compiled, not
Windows-runtime validated or formal adapter enrollment. They do not change any
of the release conditions above.

## Reference CLI sequence

Run the core from the plugin's `scripts/fidelity.py`; paths below are
placeholders, not shell strings embedded in evidence:

```text
implementation-plan <repo> --run <new-run> --json
implementation-plan <repo> --run <new-run> --check --json
verify-contract <repo> --json
init <repo> --run-id <new-run>
register-candidate <repo> --run <run> --implementer <subject> \
  --implementer-attestation <signed-principal.json> \
  --build <target=path> --app-id <target=id> --adapter <target=enrollment-id>
capture <repo> --run <run> --bundle <cell-invocation.json>
verify <repo> --run <run> --json
drift-report <repo> --run <run> --json
review-receipt <repo> --run <run> --reviewer <subject> --verdict pass \
  --attestation <externally-signed-review.json> --json
human-receipt <repo> --run <run> --reviewer <subject> --note <note> \
  --attestation <externally-signed-human.json> --json
activate <repo> --run <run> --review-receipt <receipt> \
  --human-receipt <receipt>
```

Invoke `capture` once for every contract cell, then re-run `verify`. The
production trust root is provisioned at the platform system path by an
administrator/user-presence flow; enrollments and signing keys remain outside
the agent's write domain. `authority-closure.md` supplies explicit owner-run
setup and signed-request commands, never an agent-operated shortcut to release
authority. Until a complete target OS broker is installed, stop after the
provisional comparison report: `activate` and `release-check` must fail. Once
that broker exists, run `scripts/ui_os.py release-check <repo> --require-human
--json`; activation itself still leaves editable verdict fields
pending/blocked.

`ui_os.py fidelity-check <repo> --run <run> --json` exposes the same recomputed
cell-level diagnostic report before a run is active. It includes approved /
captured / difference image pairs and bounded JSON Pointer deltas rather than
only mismatching hashes. It cannot activate a run, issue an approval or claim
release; a diagnostic report and even a provisional comparison pass exit
nonzero until machine authority exists.

The machine-local threat boundary is explicit: hashes, immutable roots, fixed adapter commands, signatures, OS provenance, and role separation prevent accidental/self-reported conformance and product-local evidence forgery. No local tool can remain independent from an attacker who controls the OS, UIOS plugin bytes, approved public root, and all private signing devices; that case requires an external CI/device farm or remote attestation authority.

## Drift and round trip

Any change to design, contract, candidate source/build, fixture, environment, adapter, capture, comparator, review, or human receipt invalidates downstream readiness. Runtime output never becomes the baseline automatically. If code reveals a legitimate missing state, export it back to an editable design artifact, review the structural difference, update the package, and repeat the frozen chain.

## Primary implementation anchors

- Figma design/node/image/variables and Code Connect APIs: `developers.figma.com/docs/rest-api/file-endpoints/`, `developers.figma.com/docs/rest-api/file-node-types/`, `developers.figma.com/docs/rest-api/variables/`, `developers.figma.com/docs/code-connect/`.
- Playwright visual, ARIA, environment, and clock controls: `playwright.dev/docs/test-snapshots`, `playwright.dev/docs/aria-snapshots`, `playwright.dev/docs/emulation`, `playwright.dev/docs/clock`.
- Apple XCUITest screenshots, element snapshots, and accessibility audits: `developer.apple.com/documentation/XCUIAutomation`, `developer.apple.com/documentation/xctest/xcuielementsnapshotproviding`, `developer.apple.com/documentation/accessibility/performing-accessibility-audits-for-your-app`.
- Android screenshot, semantics, and deterministic animation testing: `developer.android.com/training/testing/ui-tests/screenshot`, `developer.android.com/develop/ui/compose/accessibility/semantics`, `developer.android.com/develop/ui/compose/animation/testing`.
- Windows UI Automation and accessibility testing: `learn.microsoft.com/en-us/windows/win32/winauto/uiauto-usefortesting`, `learn.microsoft.com/en-us/windows/apps/design/accessibility/accessibility-testing`.
- Qt Quick Test and Squish verification points: `doc.qt.io/qt-6/qml-qttest-testcase.html`, `doc.qt.io/squish/how-to-create-and-use-verification-points.html`.
