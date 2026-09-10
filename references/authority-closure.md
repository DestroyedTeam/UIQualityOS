# Authority setup and reviewed capability closure (v0.9)

Use this when a frozen design is ready to implement but production enrollment,
native evidence, or `implementation_only` debt prevents acceptance. It does not
replace `implementation-loop.md` or turn a local observation into a release.

## Delivered scope versus remaining work

For the additional v0.10 **normal-user, unsigned** Explorer UIA / Compose JAB
workbench and exact raw-frame comparison, see `windows-native-evidence.md`.
Those executable probes do not extend this v0.9 protected signer's capture
scope or create a release-authoritative all-lane broker.
The additional v0.11 passive event/color acquisition and bounded qualification
runner are documented in `windows-qualification.md`, including the executable
native procedure and the per-lane implementation/owner/independent-qualification
checklist. They are not an enrolled broker or a substitute for the missing lanes.

| Facility | v0.9 status |
| --- | --- |
| Immutable design → plan → candidate → cell/lane comparison | Existing mandatory chain, unchanged |
| Windows public trust-root loader | Added Known Folder, same-handle path/owner/DACL checks and standard-token requirement; native API behavior awaits Windows testing |
| Public-root installation / enrollment import | Owner-operated exact-hash tools; no automatic root creation/rotation |
| Protected Windows owner tool | Source and win-x64/win-arm64 framework-dependent packages; cross-compiled, **not Windows-runtime validated** |
| Root/implementer/reviewer/human/raw-capture signing roles | Distinct CNG non-exportable signing keys; exact-payload operator confirmation plus required per-use CNG protection, no silent fallback; native policy enforcement awaits Windows testing |
| Windows native observation | Broker-launched, read-locked file set, live PID/window, unobscured desktop pixels, bounded raw UIA; signed **raw-only**, not an all-lane adapter |
| `implementation_only` successor design | Guarded copy, exact obligation/evidence mapping, independent root-enrolled signed closure, then normal new design review/freeze |
| Formal release-authoritative capture broker | **Still unavailable**: complete independently measured environment/fonts, compiled-symbol/runtime mappings, all ten lanes, per-cell state and trusted adapter enrollment are not supplied by this raw observer |

Root/enrollment readiness, a signature, a native screenshot, a JAB tree, or a
working app alone is not parity. The packaged tool is a candidate infrastructure
component, not an audited production security boundary. Do not enable formal
release authority until its native runtime, key policy, isolation and all-lane
adapter integration have actually been independently validated.

## Owner ceremony: one-time, outside the implementing agent

Use a separately controlled owner/authority account or station. The implementing
agent must remain a standard user without the authority account's credentials,
elevation, signing keys, or an automated approval channel. Names and separate
keys do not themselves establish that the reviewer is independent or that a
human performed a task. The owner enrolls only identities whose custody and role
were checked independently. Do not let one implementing agent operate every role.

This update does not run privileged commands, create production keys, start VMs,
change execution policy, install a service, or replace any product. The following
commands are explicit **owner-run future steps**, not background plugin actions.

### 1. Install the reviewed Windows tool package

Choose `assets/authority/win-x64` or `assets/authority/win-arm64`. The matching
Microsoft .NET 8 **Desktop Runtime** is required; it is not bundled. Check the
guest OS architecture and installed runtime before use. The build script is
`scripts/build_windows_authority.py --runtime <rid> --output <new-directory>`.

In an owner-opened elevated console, with the package manifest digest obtained
from the separately reviewed plugin delivery (not merely trusted from a file in
the incoming package):

```text
"<absolute-package-directory>\UIOSAuthority.exe" install-tools "<absolute-package-directory>" <manifest-sha256>
```

The command verifies every listed file and its own assembly, rejects extra files
and reparse paths, asks for `APPROVE <displayed-payload-sha256>`, and installs to:

```text
C:\Program Files\UI Quality OS\tools\<manifest-sha256>\UIOSAuthority.exe
```

Use the OS's actual Program Files path if it is not `C:\Program Files`. Below,
`AUTH` denotes that **absolute protected executable path**, not an executable
found through a writable PATH. Commands below use cmd.exe-style quoting; when
using PowerShell, invoke the quoted executable with `&`. No `.ps1` execution or
execution-policy bypass is needed. Existing tool versions remain intact.

### 2. Retain an existing root, or explicitly establish a new authority

If the contract already pins a root, recover its **exact public file and existing
private authority**, not an invented replacement. A SHA256 pin cannot recreate
the key. A freshly generated key never matches an old frozen pin.

Only when the owner explicitly chooses a **new** authority:

```text
"<AUTH>" create-key root authority-root:<owner-id> "<new-public-root.json>"
```

Only the public file is exported. Keep the displayed root key ID and exact file
SHA256. Import that public file on the target verifier OS:

```text
Windows owner console:
"<AUTH>" install-root "<public-root.json>" <exact-root-file-sha256>

macOS/Linux owner terminal:
sudo python3 "<absolute-plugin>/scripts/authority.py" install-root --public-root "<public-root.json>" --expected-sha256 <exact-root-file-sha256>

Normal non-elevated verifier account:
python3 "<absolute-plugin>/scripts/authority.py" doctor --expected-sha256 <exact-root-file-sha256>
```

The POSIX installer requires an owner-operated TTY and typed hash confirmation;
it writes a root-owned public file, never a private key. Production locations are
`/Library/Application Support/UI Quality OS/trust-root.json` (macOS),
`/etc/ui-quality-os/trust-root.json` (Linux), and the protected Windows Known
Folder above. A home-directory file or environment override is not a fallback.

An existing root needs its exact previous hash as the final Windows argument or
POSIX `--replace-expected-sha256`. Preserve the generated
`trust-root.previous-<old-sha256>.json`. A root rotation requires a **new reviewed
design/fidelity contract**, never editing the pin inside an old frozen run.
An old public-file backup does not restore a lost private key.

### 3. Create and enroll distinct principals

The actual principal/custodian operates its own protected key; transfer public
descriptors to the root owner for inspection and enrollment. Examples:

```text
"<AUTH>" create-key implementer implementation-agent:<builder> "<builder-public.json>"
"<AUTH>" create-key reviewer independent-agent:<reviewer> "<reviewer-public.json>"
"<AUTH>" create-key human human-user:<acceptor> "<acceptor-public.json>"
"<AUTH>" create-key capture native-capture:<observer> "<observer-public.json>"
"<AUTH>" enroll <root-key-id> "<principal-public.json>" "<new-enrollment.json>"
```

Repeat enrollment for each actual principal, not aliases of one key. Import
public signed enrollments as the standard verifier user:

```text
python3 "<absolute-plugin>/scripts/authority.py" import-enrollment --file "<enrollment.json>" --trust-root-sha256 <exact-root-file-sha256>
```

`native-capture` enrollment is a separate v0.9 raw-observer protocol. It cannot
be installed as a formal `adapter` enrollment. No generic arbitrary-message,
caller-screenshot, `adapter-capture`, or self-reported-pass signing endpoint is
provided. Signing-role keys cannot sign another role's requests.

## Bound native observation without a capability-before-coding deadlock

On the implementation host, after checking the immutable plan, create a request
for an **actual work-order cell ID**, not a fabricated page/state:

```text
python3 "<absolute-plugin>/scripts/authority.py" prepare-native "<repo>" --run <implementation-run> --cell <exact-cell-id> --build "<unpacked-Windows-package>" --executable "<relative/path/App.exe>" --guest-build-path "C:\Program Files\UI Quality OS\builds\{file_set_sha256}" --output "<new-native-request.json>"
```

The placeholder is replaced with the measured portable file-set digest; the CLI
prints the resulting protected guest destination. This binds every file's path,
size and bytes, the plan/contract, requested cell and nonce. A candidate binding
is included if a matching candidate already exists; otherwise it remains null
so capability-remediation acquisition does not require the formal adapter it is
trying to establish. It is **not** registration or verification of that state.

After owner authorization, transfer the exact package/request to the guest:

```text
"<AUTH>" stage-build "<incoming-package>" "<new-native-request.json>"
"<AUTH>" capture <capture-key-id> "<new-native-request.json>" "<new-output-directory>"
```

Staging creates an isolated read-only-to-product copy; it neither replaces nor
launches the installed app. Capture is a **separate** explicit action: it launches
the staged executable with the interactive shell's **standard-user token**,
not the elevated authority token. Close other instances first; forwarded or
already-running processes are rejected. The owner manually navigates to the
requested state and foregrounds its top-level window. No product controls are
clicked by the collector; unrelated processes are not stopped, and the launched
process is left open for normal closure. Products must use their independently
approved isolated QA profile; the toolkit does not invent safe launch arguments.

The observer holds package files read-locked, checks live image/PID/start-time,
rejects secure/locked, minimized, off-screen, cloaked or overlapping windows, and
collects actual desktop pixels plus a bounded raw UIA tree. It does not use an
app-supplied `WM_PRINT` image. Raw observations remain false for all three formal
flags even when their external signature verifies:

```text
python3 "<absolute-plugin>/scripts/authority.py" verify-native --capture "<capture.json>" --request "<original-request.json>" --enrollment "<capture-enrollment.json>" --trust-root-sha256 <exact-root-file-sha256>
```

This verifies the root/capture signature chain, exact request/nonce binding and
`frame.png`/`uia.json` bytes. It does **not** establish that the declared cell was
actually shown, a later build is identical, native fonts match, or a lane passed.

### Windows provider boundary

Do not merge these different evidence types:

- **Explorer-owned tray**: Windows shell UIA elements such as
  `SystemTray.NormalButton` belong to Explorer, not the app PID. The current
  app-window observer refuses these; shell-owned provenance needs a dedicated
  independently validated adapter, not relaxing the PID check.
- **Compose app content**: Windows accessibility uses **Java Access Bridge**.
  A raw UIA `SunAwtFrame`/`SunAwtCanvas` Pane is not evidence that Compose has no
  semantics. Inspect packaged `jdk.accessibility`, actual JAB opt-in and the live
  JAB tree in the independently authorized QA session. This collector does not
  supply a JAB reader. A successful JAB tree does not prove screen-reader tasks,
  focus/navigation parity, or every state in the matrix.
- **Linux**: preserve the applicable framework's real unsupported status; do not
  copy a Windows JAB result into Linux's accessibility gate.

## Close `implementation_only` through a new reviewed design

The new route preserves frozen parent bytes and starts an **unauthorized draft**:

```text
python3 "<absolute-plugin>/scripts/capability_closure.py" begin "<repo>" --from-run <frozen-staged-design> --new-run <successor-design> --initiator implementation-agent:<builder>
```

In the successor only:

1. Preserve every parent target/state/environment cell and all ten lanes. Acquire
   actual target-specific proof for **every** original obligation. Re-render and
   review native-font/reference differences; retain both provenance and assets.
2. Rebind embedded prototype/fidelity run IDs, current context/research and the
   independently established root pin. Reuse only current evidence. Do not copy
   a parent approval to a changed design. Perform the normal human direction
   selection. Material visual/interaction changes still require design approval.
3. Import real proof as target-scoped DesignPackage artifacts. Once every debt
   is actually resolved, author debt-free `uios.style-fit/v0.4`, removing the
   stage **only in this draft** and setting previously blocked gates to actual
   evidenced `pass`, not `not_applicable`. This is not yet authorization.
4. Make a resolution array with exactly one item per original obligation:

```json
[
  {
    "obligation_id": "<original-obligation-id>",
    "target": "<original-target>",
    "evidence_artifact_ids": ["<actual-target-proof-artifact-id>"],
    "verification_note": "<substantive independently reproducible result and exact provenance>"
  }
]
```

5. The independent reviewer inspects the actual evidence, not just this map:

```text
python3 "<absolute-plugin>/scripts/capability_closure.py" prepare-review "<repo>" --run <successor-design> --resolutions "<resolution-map.json>" --reviewer independent-agent:<reviewer> --finding "<actual detailed independent finding>" --output "<new-closure-request.json>"
"<AUTH>" sign-approval <reviewer-key-id> "<new-closure-request.json>" "<new-signed-closure.json>"
python3 "<absolute-plugin>/scripts/capability_closure.py" attach-receipt "<repo>" --run <successor-design> --receipt "<new-signed-closure.json>"
```

The receipt binds parent stage, successor contract/context/style-fit and every
target/evidence mapping. The initiator and selector cannot self-review under an
identity alias. Missing/stale/unsigned proof, omitted cells/obligations, changed
comparison policies or a per-cell switch to a looser policy are rejected. This
route is not a mechanism for changing comparison tolerances.

6. Run normal design `submit → independent review → verify-review → freeze →
   activate`. The closure receipt's CAS bytes are protected by the new
   implementation plan. Old candidates/receipts remain immutable and cannot be
   retroactively relabeled. Derive a **new implementation run**, bind exact new
   builds, and capture/review every required cell again.

## Formal principal, independent review and human acceptance

These preparation commands emit **unsigned requests**, not approvals:

```text
python3 "<absolute-plugin>/scripts/authority.py" prepare-principal "<repo>" --run <new-implementation-run> --identity implementation-agent:<builder> --build <target>=<absolute-build> --app-id <target>=<actual-app-id> --adapter <target>=<actually-enrolled-adapter> --output "<principal-request.json>"
```

Repeat `--build`, `--app-id`, `--adapter` for every delivery target. Do not invent
an adapter name to fill this command. Sign with the actual implementer-role key
using `sign-approval`; supply that signed file as `register-candidate
--implementer-attestation`. A raw-observer key is not a formal adapter.

Only **after** independently authoritative native evidence has made every
required machine lane pass:

```text
python3 "<absolute-plugin>/scripts/authority.py" prepare-review "<repo>" --run <run> --identity independent-agent:<reviewer> --finding "<actual finding>" --output "<review-request.json>"
python3 "<absolute-plugin>/scripts/authority.py" prepare-human "<repo>" --run <run> --identity human-user:<acceptor> --note "<actual completed task observations>" --output "<human-request.json>"
```

The actual independent reviewer/human inspects the same evidence and operates
their protected signing role. The signer supplies human-presence metadata only
after exact-payload confirmation and required CNG use; the caller cannot assert
it. Import signed files through normal `fidelity.py review-receipt` and
`human-receipt`, verify them, activate the exact candidate, and run:

```text
python3 "<absolute-plugin>/scripts/ui_os.py" release-check "<repo>" --require-human --json
```

Do not use `|| true`, skip a missing broker, supply an invented root, fake an
identity's presence, or publish after a nonzero result. A native runtime test and
complete all-lane formal adapter remain prerequisites; this release does not
claim to have supplied or exercised them. An unchanged infrastructure blocker is
not a reason for repeated product rebuilds.

## Validation and rollback boundaries

Before production use, independently execute Windows x64/arm64 installation,
ACL/reparse race rejection, standard-token checks, CNG per-use prompt and
non-exportability, cross-role rejection, exact staged-process capture, stale and
tampered evidence rejection, and relevant framework provider probes. Then review
key custody, loaded-runtime/code integrity and operator isolation. Cross-compile,
protocol unit tests and mocked ACL checks cannot establish these properties.

The tool does not change PowerShell policy or provision a bypass if the native
API or CNG policy is unavailable. Stop and record the exact error. No guest,
daily app or frozen evidence is automatically migrated by plugin installation.

Rollback tools by invoking the previous protected version directory. Rollback a
public root only through the same owner-operated exact-old-hash import ceremony
and its matching reviewed baseline. Do not delete CNG keys or alter old evidence
to make rollback look successful; private-key lifecycle needs separate approval.

Primary API references, rechecked 2026-09-09:
[CNG UI protection](https://learn.microsoft.com/en-us/dotnet/api/system.security.cryptography.cnguiprotectionlevels),
[Windows key storage properties](https://learn.microsoft.com/en-us/windows/win32/seccng/key-storage-property-identifiers),
[standard-user token launch](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-createprocesswithtokenw),
[Compose desktop accessibility](https://kotlinlang.org/docs/multiplatform/compose-desktop-accessibility.html).
