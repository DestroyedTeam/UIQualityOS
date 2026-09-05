# macOS native acquisition and reversible local trials (v0.8)

## Two separate delivery lanes

**Formal product release** retains the frozen trust-root pin, target matrix, all ten non-compensating lanes, native capability obligations, independent review and required human acceptance. A single Mac, same-user collector or local trial record does not establish it. No formal gate consumes a local trial receipt.

**Explicitly requested local development installation** is a different, reversible user action. Do not loop-block that request on infrastructure needed only for formal release. The product owner must keep a verified application rollback archive and a separate data backup, use the product's installer, inspect the exact installed build, exercise real tasks, and disclose remaining design/runtime differences. This does not permit silent installation without a user request. Label it **installed local development trial**, not accepted parity or multi-platform release.

## Native collector provisioning

Run from the installed plugin (Python 3, Xcode Command Line Tools/full Xcode, macOS 14+):

```text
python3 <plugin>/scripts/macos_capture.py install
python3 <plugin>/scripts/macos_capture.py doctor
```

The installer compiles `native/macos/Capture.swift`, ad-hoc signs it without a keychain identity, tests it, and atomically installs `~/Applications/UIOS Capture.app`. An existing collector is preserved as a separately named backup. No product is installed or modified, no daemon/LaunchAgent starts, no private key is generated, and no system trust-root file is created. Restoring a collector means moving its saved app bundle back with no capture in progress; do not modify product state for a collector rollback.

`doctor` reports actual Screen Recording and Accessibility permission. If missing, `request-permissions` invokes the macOS consent UI; the user grants it in System Settings. Never edit/reset TCC, automatically click security approvals, or infer permission from another application's consent. Test from the same invocation context that will collect the product.

```text
python3 <plugin>/scripts/macos_capture.py windows --pid <live-pid>
python3 <plugin>/scripts/macos_capture.py inspect-app --app <actual-installed.app>
python3 <plugin>/scripts/macos_capture.py capture \
  --pid <live-pid> --window <OS-window-id> --app <actual-installed.app> \
  --expected-app-sha256 <inspect-app.bundle_sha256> \
  --output <new-directory-under-existing-parent> --label <actual-state>
```

The installed native executable can also be invoked directly at `~/Applications/UIOS Capture.app/Contents/MacOS/UIOSCapture` with those same commands. This avoids depending on a product-local adapter.

Acquisition checks PID/UID/start time, `proc_pidpath`, bundle identifier, signed app executable and complete bundle file/link digest before and after capture. `SecCodeCheckValidity` binds the live process to the measured app CDHash, including the on-disk replacement case. ScreenCaptureKit selects the actual OS window belonging to that PID; the caller cannot provide a screenshot, semantic tree, or pass verdict. A changed/closed/moved/resized window or changed build fails. Capture output is a new directory, never an overwritten baseline.

Outputs are `capture.json`, `frame-*.png`, and `accessibility.json`. Raw AX facts are gathered only for the uniquely bounds-matched window. Denied/ambiguous/partial AX data is labelled explicitly; it is not an accessibility pass. The collector neither invokes actions nor navigates the product. A task operator can use the normal UI, then collect each actual state. Titles, values and pixels may include user content: keep captures local and target only the intended app/window.

Optional `--frames <1..120> --interval-ms <16..1000>` samples sequential OS screenshots for at most a requested 30-second sampling budget. Actual acquisition timestamps are recorded. This is **not** a fixed-FPS motion/performance audit. Whole-bundle hashing also does not attest every loaded dependency. Every output remains `release_authoritative=false`, `machine_parity_passed=false`, `release_eligible=false`: acquisition is independent of product inputs, but the same-user environment is not an external attestation authority.

Opt-in GUI regression: `python3 <plugin>/tests/native_macos_smoke.py`. It creates/closes only a fixture app and checks real frames/AX, mismatched build, caller PNG, overwrite, live executable replacement and dead PID rejection. Fixture success never certifies a product.

## Bind the product owner's existing installation evidence

Do not invent another installer or rewrite old evidence. After the user-authorized product installer has run, bind the real files:

```text
python3 <plugin>/scripts/local_trial.py record-installed \
  --repo <repo> --run <existing-implementation-plan-run> \
  --app <actual-installed.app> \
  --build-artifact <real-packaged-artifact-file> \
  --installed-artifact <matching-app-relative-artifact> \
  --rollback-archive <real-previous-app.zip> --data-backup <real-backup-file-or-directory> \
  --install-log <actual-install-log> --authorization-file <record-of-user-instruction> \
  --tasks-report <optional-actual-task-report>
```

`--tasks-report` is optional. The command fully revalidates the existing frozen design/implementation plan without runtime trust, verifies installed code signing, compares the packaged artifact bytes with the installed counterpart, hashes the installed bundle, checks rollback archive CRC and product identity, and hashes backup/log/authorization files. A packaged JAR comparison proves that JAR, not unmeasured compiler/source provenance. The observed Git revision and that narrower build-binding scope stay explicit. The authorization file is a transcript/record of the actual user's request, not a generated cryptographic human signature. A log or screenshot alone is never labelled functional acceptance.

Records are append-only under `~/.codex/ui-quality-os/local-trials/<id>/`, outside plugin/product/app trees. No `.ui-os` design, evidence, verdict, or active runtime binding changes. Changes to app, plan, backup, authorization or referenced evidence invalidate re-verification. A new install/build gets a new record, not an updated receipt.

```text
python3 <plugin>/scripts/local_trial.py capture --record <record.json> \
  --pid <actual-installed-pid> --window <OS-window-id> --label <real-state>
python3 <plugin>/scripts/local_trial.py verify --record <record.json>
```

The capture subcommand invokes the installed collector itself and enforces the recorded installed bundle hash. `verify` shows whether installation evidence remains intact, whether native UI was observed, whether a task report was supplied, and which formal obligations remain. It never promotes local observations to formal release or deletes a frozen obligation. A failed task belongs in a new fix/new install record; do not claim installation alone proves UI readiness.

## Stage-aware reporting and remaining formal infrastructure

`fidelity.py verify-design-contract` performs the same canonical frozen-design validation as implementation planning, reports actual design authorization, and separately reports availability of the pinned system trust root. It is not an alternative runtime verifier. Existing `verify-contract`, registration, capture, activation and release remain trust-enforcing. `ui_os.py report` no longer lets stale runtime evidence erase true design authorization; it retains the complete error list and blocks runtime binding/release.

Formal authority still requires an independently controlled, system-provisioned public root matching the already-approved pin and protected external signing/enrollment/user-presence services. The private keys cannot be recovered from a public hash or replaced with newly invented keys. Do not change global system-directory permissions, provision a fake matching file, put signing secrets in product/plugin/Codex-readable storage, or declare unsupported targets passed. Provisioning a new legitimate authority requires its actual authorized administrator/signing path and, where the pin differs, a newly reviewed baseline—not mutation of a frozen design. This is not a prerequisite for the separately authorized, reversible local trial described above.

Primary references: [Apple SCScreenshotManager](https://developer.apple.com/documentation/screencapturekit/scscreenshotmanager), [ScreenCaptureKit screenshot introduction](https://developer.apple.com/videos/play/wwdc2023/10136/), [SecCodeCheckValidity](https://developer.apple.com/documentation/security/seccodecheckvalidity(_:_:_:)). The shipped SDK headers and actual live GUI regression are the implementation evidence.
