# Windows native evidence workbench (v0.10.2)

For the distinct source-only v0.14 JAB callback/focus/text producer, read
[Windows JAB trace](windows-jab-trace.md). It captures no pixels, remains native-unqualified,
and does not resolve physical font/glyph/resource, AT, lifetime or release gaps.

This is executable acquisition and comparison infrastructure, **not a formal
all-lane release broker**. It fills previously missing Windows shell UIA, Compose
JAB and compiled-declaration acquisition. No product, frozen run, VM, signing key
or user permission is modified by plugin installation.

For the separate v0.13 DXGI output-present candidate and the GDI stale-first-frame
problem, read `windows-presentation.md`. It adds native timestamped acquisition,
not product paint proof or completed Windows qualification. Keep the initial GDI
snapshot, output timeline, renderer causality and formal release verdict distinct.

## What is now implemented

- `assets/probes/win-x64/UIOSProbe.exe` and `win-arm64/UIOSProbe.exe`: a .NET 8
  **Desktop Runtime**, standard-user **WinExe** collector. It creates no console,
  does not foreground a window, launch an app, inject input, write the clipboard,
  toggle JAB, change settings or elevate. All native behavior still needs guest
  qualification; cross-compilation is not runtime acceptance. The .NET apphost
  can show a missing-runtime dialog before this native code starts; prefer the
  preflight/child-only GUI suppression runner in `windows-qualification.md`.
- **App UIA**: bounded raw tree, native role/name, pattern availability, bounds,
  focused/focusable/enabled/visible state. No `Invoke` or `SetFocus` is imported.
- **Compose JAB**: load the exact DLL from the measured package; 64-bit JDK 9+
  IPC, bounded message-pumped traversal, release every Java object, native action
  metadata, focus/selection and available text attributes. No mutation APIs.
  UIA Pane results cannot substitute for this provider.
- **Explorer tray**: resolve `Shell_NotifyIconGetRect` using a product-owned HWND
  plus actual notification ID, intersect with exactly one button from the
  **actual shell PID**, and capture the native icon rectangle. Tooltip/name alone
  is not product ownership. Keep the UIA button bounds separate from icon bounds.
  Optional discovery inventories at most 128 product windows (including IME and
  message-only windows), then tests at most 32 explicit UID hints / 4096 OS
  queries. Without hints the legacy ID set is only 0–31, not a claim of full
  discovery. Use repeatable `--tray-uid <actual-id>` hints from the actual runtime
  dependency/registration, or an explicit identifier; never guess ID 1000 from
  a framework name or select the first named button. Nonzero GUIDs are
  rejected: Windows ignores HWND/ID for that lookup, so a caller-supplied GUID
  cannot establish product ownership without a separate registration producer.
- **Environment**: OS DPI, locale, light/dark preferences, high contrast, text
  scale when available, client-area animation and HWND focus; real native/process
  architecture, including x64-on-ARM64 emulation. Null means unknown, not default.
- **Fonts**: hash requested package fonts or `os-fonts/<filename>` from the OS
  Known Folder; preserve JAB-reported family/size separately. An installed file
  or provider family does not prove the exact glyph renderer used that file.
- **Build/window**: compare the complete file set and hold read locks; verify
  PID/session/start-time/executable path before/after. Reject reparse/duplicate
  paths, wrong process, desktop lock, clipping, occlusion and within-sample
  rectangle changes. Already-loaded JVM classes are **not** memory-attested.
- **Sampling**: 1–20 timestamped native frames, bounded to a requested 10-second
  interval budget and 30-second process watchdog. Not a 60-fps motion campaign.
- `windows_evidence.py jar-symbols`: parse actual `.class` declarations from a
  hash-pinned JAR, not source regexes or strings. Fully qualified owner, method
  and descriptor are required for a unique exact declaration. Multi-release or
  overload ambiguity is not a unique runtime binding.
- `windows_evidence.py inspect/compare`: check every requested sample/selector,
  exact native provider, PNG bytes/dimensions and OS predicates; compare every
  frame with the unchanged plan reference using the existing fidelity comparator.
  No resize, crop, background removal, tolerance inflation or baseline rewrite.

## Shortest normal-user validation sequence

This sequence is for the product task's already authorized **serial Windows QA
session**, not permission for UIOS maintenance to touch its desktop. Inspect the
package manifest digest from the independent plugin delivery. Use the probe
matching the DLL/process architecture: an x64 JAB DLL needs the x64 probe and
runtime even on an ARM64 OS. Keep the ordinary isolated QA app already running.

1. Derive a new request from the existing immutable implementation plan. Supply
   the current live PID/HWND, exact unpacked build, actual guest path and native
   selector map. The map must preserve every frozen semantic ID/runtime locator:

```json
{
  "components": [
    {
      "component_id": "<frozen semantic ID>",
      "runtime_locator": "<unchanged frozen runtime locator>",
      "provider": "jab",
      "match": {"name": "<observed stable accessible name>", "focused": true}
    }
  ],
  "environment_predicates": {"dpi": 144, "high_contrast": false}
}
```

The example values are **not** a project default. Resolve them from the actual
design and target observation. Supported providers are `uia`, `jab`,
`explorer-uia` (the last is selected by the probe's `--provider tray`). Identity
matching is exact and type-sensitive; no eval, regex, broad first-hit selection
or bool/integer coercion. An authored map is not an independent design approval.

```text
python3 "<PLUGIN>/scripts/windows_evidence.py" prepare "<repo>" --run <implementation-run> --cell <exact-cell-id> --build "<exact-unpacked-package>" --guest-build-path "<actual-Windows-package-path>" --executable "<relative/App.exe>" --pid <actual-pid> --hwnd <actual-hwnd-decimal> --provider jab --bridge "<actual-packaged-path/windowsaccessbridge-64.dll>" --bindings "<map.json>" --font-file "os-fonts/segoeui.ttf" --samples 1 --output "<new-request.json>"
```

For tray acquisition, use `--provider tray --hwnd 0 --tray-name "<actual name>"`
to request bounded legacy discovery. Add `--tray-uid <actual-id>` when the
notification ID is known but its live owner HWND needs discovery. The UID is
not a pixel/identity waiver: every pair still needs OS registration and exact
UIA binding. Alternatively use `--tray-identifier <file>` containing
`owner_hwnd`, `uid`, `guid` (null or all-zero only), and `name`. Explicit owner HWND
must belong to the measured product. The renderer shell HWND is measured
separately and must not be substituted for the product owner HWND.

2. Run the **windowless executable** in the same normal-user session. From an
   existing launcher or authorized inline PowerShell command (no `.ps1`, policy
   change or elevation):

```text
Start-Process -FilePath '<absolute-probe-package>\UIOSProbe.exe' -ArgumentList '--request "<request.json>" --output "<new-output-dir>"' -Wait
```

Schedule this after the declared state is actually visible; do not open a new
console over a transient shelf. The probe itself never changes focus. A timed-out
provider emits `timeout.json` and exits 124; any error emits `error.json`, not a
passing observation. Both paths retain a bounded, flushed `diagnostics.jsonl`
with exact request hash and native failure stages; `error.json` hashes that
file. Output folders are never overwritten. Protect raw traces
like other QA artifacts; they can contain the app's accessible text.

3. Back on the implementation/verification host, inspect and optionally compare:

```text
python3 "<PLUGIN>/scripts/windows_evidence.py" diagnose --request "<original-request.json>" --diagnostics "<output-dir>/diagnostics.jsonl"
python3 "<PLUGIN>/scripts/windows_evidence.py" inspect --request "<original-request.json>" --observation "<output-dir>/observation.json"
python3 "<PLUGIN>/scripts/windows_evidence.py" compare "<repo>" --run <implementation-run> --request "<original-request.json>" --observation "<output-dir>/observation.json"
python3 "<PLUGIN>/scripts/windows_evidence.py" jar-symbols --jar "<actual-app.jar>" --sha256 <measured-jar-sha256> --query TrayView
python3 "<PLUGIN>/scripts/windows_evidence.py" jar-symbols --jar "<actual-app.jar>" --sha256 <measured-jar-sha256> --match '<actual.owner.Class#method(JVM-descriptor)return-type>'
```

`inspect` nonzero means incomplete/stale/ambiguous raw bindings. `compare`
nonzero preserves real pixel/size failures. Exact-symbol mode exits nonzero for
zero/multiple declarations. A zero exit is only that command's **raw** result;
`signature_verified`, `machine_parity_passed`, `release_authoritative` and
`release_eligible` remain false. No capture is imported into a frozen run or
formal release by these commands.

## Native failure diagnosis and v0.10.1 boundary

The reported 19-window JVM exceeded v0.10.0's 16-window inventory cap before
notification matching; its reported UID 1000 was also outside the default 0–31
set. The bounded inventory and explicit UID-hint path address those source-level
limitations. They do **not** relax product HWND ownership, name equality,
Button type, visibility, shell PID/session, complete icon-rectangle containment,
unique match or any design threshold.

The second reported failure (OS GetRect success but no unique UIA button) does
not yet have a reproduced native root cause. v0.10.1 replaces the opaque global
`FindAll` prefilter with `RawViewWalker` under **OS-measured, visible shell HWNDs
overlapping the icon**. This is a scoped provider-acquisition correction, not a
claim that the actual guest mismatch has already been fixed. The native ancestor
must also belong to the real shell in the current session. An incomplete search,
ambiguous match or unreadable candidate remains a failure even after one match.

Diagnostic stages expose: product window class/visibility/PID; attempted UID
set and OS HRESULT counts; successful GetRect's actual physical rectangle;
measured shell roots; visited-node/name/Button/containment/match counts; native
UIA name, control type, PID/session, exact rectangle strings; inspected ancestor
chain or explicit not-inspected reason; every candidate rejection reason; and
foreground HWND before/after failure when available. No diagnostic value is
copied from a desired design assertion or used as an approval.

Bounds: 32 overlapping shell roots, 2000 UIA nodes, depth 40, 8 seconds per UIA
search; 256 detailed candidates per search; 768 diagnostic records plus one
truncation marker and 4 MiB total. The existing 30-second process watchdog
remains. Root-entry records flush before entering a potentially blocking UIA
provider; a timeout
can leave a partial but useful prefix. `diagnose` validates the stream/request
binding and summarizes failures; a failed/incomplete producer exits nonzero.
A reported ready state is still unsigned and never grants release.

For serial revalidation, generate a **new request with the current live PID and
current HWNDs after every JVM restart**. Do not reuse historical PID/HWND examples.
When receipt verification depends on the original host's local attestation key,
prepare on that already authorized host using the exact guest package and
unchanged frozen inputs, then transfer the request; do not copy private keys or
fake portable verification. Keep old error/timeout files intact. Use a new short
Windows output directory when path length matters, without changing frozen or
packaged input bytes.

## v0.10.2: diagnostic lifecycle and literal native names

A returned v0.10.1 trace established that the intended tray Button was reached,
with the actual shell PID/session and exactly matching GetRect bounds. Its name
had a leading `U+0020`; `name_not_exact` was the sole base-filter rejection.
There is **no** trim, alias, fuzzy matching or automatic selector rewrite in this
patch. A new raw request may bind the exact observed native string (including
whitespace) while keeping frozen semantic IDs/runtime locators unchanged. That
native label remains distinct from user-facing product copy or design approval.
`diagnose` now displays codepoints for candidates rejected only by name.

The real crash occurred after capture/diagnostic writing: opening
`diagnostics.jsonl` through `File.ReadAllBytes` while its writer was still open
caused a Windows sharing violation. Sharing compatibility is bidirectional;
increasing only the writer's sharing flags is not a lifecycle fix. `Seal()` now
flushes and **closes** the writer before hashing, for both success and failure,
is idempotent, and rejects later journal writes. The production `ProbeRunner`
preserves the original exception, records secondary reporting/closing failures
separately, and uses create-new `error.json` (or `error-reporting-failed.json`
when the primary report path is blocked) without overwriting evidence. If the
filesystem cannot persist any report, the process still returns nonzero rather
than an unhandled CLR exception.

A late terminal-output error may occur after the journal was sealed. Therefore
`diagnose` also checks request-bound terminal reports and the existence/binding
of `observation.json`; `capture.ready` and PNGs alone do not mean the producer
completed. Terminal failure/timeout overrides a ready diagnostic prefix.

A cheap **filesystem-only** regression is available before opening any product:

```text
UIOSProbe.exe --self-test-io --output <new-short-fixture-directory>
```

This creates isolated fixture subdirectories and `self-test.json`: close-before-
hash success, original capture error, failure after sealing, secondary context
failure, blocked error-report path, preserved bytes/digest and no-overwrite. It
uses the same production diagnostic writer/runner, no UI API, app launch, input,
clipboard, registry, private key or permission changes. A successful fixture
must exit 0 and keep `native_ui_tested=false` and all release flags false. It is
not a producer campaign or substitute for the product's separate serial native
capture. Follow it with a **fresh** request using current PID/HWND and the exact
observed label; preserve earlier error/ready-without-manifest evidence.

## Remaining formal closure — do not collapse these into one “missing root”

For the v0.11 passive event producer, observed Windows system colors and exact
package-bound serial qualification workbench, read `windows-qualification.md`.
For v0.12 JAB text/focus endpoints, dense frames and the raw ten-lane coordinator,
read `windows-measurement-broker.md`; its native qualification is separate.
That executable increment retains all raw-only flags and does not close the
remaining formal facilities below.

1. **Reviewed native measurement mapping**: the old reference may describe an
   SVG glyph while OS geometry describes a tray hit target; abstract intended
   actions are not raw `InvokePattern` names. A source-level Kotlin extension
   name is not automatically a unique JVM declaration/runtime component. Specify
   and independently review these mappings and actual native reference/font
   environments in a **new** design, preserving the old frozen run. Do not copy
   expected contract values into measured observations.
2. **Actual per-lane evidence producers**: source tokens/packaged asset bytes
   cannot alone prove rendered use; focus samples cannot prove a complete
   traversal/origin restoration; action availability cannot prove invocation
   outcomes; sparse frames cannot prove 60-fps easing/interruption; JAB cannot
   prove a screen-reader task campaign. The frozen interaction/motion/a11y
   assertions still need executable target-specific campaigns and real outcomes.
3. **Complete protected broker integration**: the new probe is an unsigned,
   standard-user diagnostic component. Its JSON is not an authoritative transport
   and must not be passed to a generic signer. The production broker still needs
   independently qualified acquisition/campaign producers, protected IPC and
   role-enrolled signing of internally measured records, exact environment,
   code/runtime/cell roots, then core capture/verification integration. The
   current legacy core deliberately rejects adapter-selected inputs for formal
   release. This release does **not** replace that guard with a self-reported flag.
4. **Owner-only custody/acceptance**: only after a real independently qualified
   broker exists, use `authority-closure.md`: owner installs reviewed tools and
   exact public root; independently enrolls distinct custodians; reviewer/human
   inspect the bound evidence and sign their own factual approvals. The agent
   prepares requests and verifies public signatures; it does not operate their
   approval prompt. Installing a root alone cannot close items 1–3.

Guest handback should test: x64/ARM64 distinction, no focus theft, live JAB tree
and released objects, actual tray ID/owner intersection, null versus observed
environment, missing/wrong bridge, duplicate labels, PID/build replacement,
off-screen/occluded/locked capture, within-frame movement, watchdog timeout,
mutated frame/request rejection, and zero-tolerance comparison. Preserve failed
attempts and state which are source/unit-tested versus guest-runtime verified.

Build only (no GUI): `build_windows_authority.py --tool probe --runtime <rid>
--output <new-directory>`. Native API reference checks on 2026-09-09:
[JAB API](https://docs.oracle.com/en/java/javase/21/access/java-access-bridge-api.html),
[OpenJDK ABI definitions](https://github.com/openjdk/jdk21u/blob/master/src/jdk.accessibility/windows/native/include/bridge/AccessBridgePackages.h),
[notification icon rectangle](https://learn.microsoft.com/en-us/windows/win32/api/shellapi/nf-shellapi-shell_notifyicongetrect),
[GUID lookup ignores HWND/ID](https://learn.microsoft.com/en-us/windows/win32/api/shellapi/ns-shellapi-notifyiconidentifier),
[UIA search scope and raw subtree walking](https://learn.microsoft.com/en-us/dotnet/framework/ui-automation/obtaining-ui-automation-elements),
[Windows file sharing compatibility](https://learn.microsoft.com/zh-cn/windows/win32/api/fileapi/nf-fileapi-createfilew).
