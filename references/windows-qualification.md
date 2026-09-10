# Windows producer qualification workbench (v0.11/v0.12/v0.13)

For the distinct source-only v0.14 JAB callback/focus/text producer, read
[Windows JAB trace](windows-jab-trace.md). It captures no pixels, remains native-unqualified,
and does not resolve physical font/glyph/resource, AT, lifetime or release gaps.

This is executable acquisition/qualification infrastructure, **not a completed
all-lane release broker**. It does not enroll a role, install a root, accept a
caller screenshot, sign observations, or set any formal release flag true.
Source/unit/build validation and consumer native execution are separate records.

The first transport bundle is `0.11.0-rc.1`, an **opt-in candidate**. It includes
the 0.10.4 delta/total hotfix but is kept separate from the installed 0.10.4
package so an in-progress native campaign keeps its exact binary identity.
Neither preparing the archive nor passing host tests marks it Windows-qualified.

### Actual v0.11 evidence reviewed on 2026-09-10

The returned native campaign used the x64 probe/JVM on Windows ARM64. The pinned
0.11 scripts were extracted from the original archive, not replaced by new source.
All 119 transported files matched their manifest bytes and sizes. Baseline,
stale-file, wrong-name and passive-events met their respective fixed raw oracles;
the original missing-hostfxr round did **not**. The passive trace observed 5036 ms,
zero callbacks, and successful hook cleanup. This qualifies only the reviewed
fixed raw-case behavior, not nonempty callbacks, JAB, native ARM64 probe, AT, full
fidelity, protected custody or release. The independently reviewed x64 manifest
is `e1e73345803d2ef5f1c656c3969e99d4d13c8b73f8535587baa404ca05f6b68e`;
EXE `bff1c229a9cc3437cf7d78d039c93db4088d28c3e0d831965ccd5ab0ff0962d4`.
The separate receipt retains the failed round and its original stderr. These
facts do not qualify changed v0.12 binaries.

The next opt-in v0.12 candidate adds JAB text/selection and virtual-focus endpoint
queries, bounded dense frame acquisition, runtime preflight, and a working raw
ten-lane coordinator interface. See `windows-measurement-broker.md`; do not
replace the installed stable tool or an in-flight campaign's exact pins.

v0.13 additionally implements distinct DXGI output-present acquisition and a
strict original-byte inspector. See `windows-presentation.md`; it keeps stale
first-frame/pointer/timeout evidence instead of treating a foreground HWND as
product paint proof. It is a separately pinned candidate, not an installed or
Windows-qualified successor. The serial operator owns native execution.

## Implemented in this increment

- Existing literal Explorer UIA + product-owned HWND/UID and Compose JAB readers
  remain distinct. No name trimming, UIA-Pane-as-JAB, or glyph/hit-rect conversion.
- `UIOSProbe.exe` additionally supports a bound v0.11 request with
  `event_duration_ms=1000..10000`. It passively observes global foreground
  **PID/HWND metadata only**, and Win32 focus events scoped to the actual product
  PID. It never injects input or maps shell focus to a notification item.
- WinEvent hooks are registered, pumped and removed on the same MTA worker,
  callbacks are retained, there is no in-process DLL injection, and the journal
  has a 1024-record budget. Overflow/startup/cleanup failure stays a failure.
  `events.json` keeps original data (including failed/interrupted observations),
  request hash, requested/measured duration and raw uint32 native timestamps.
  Callback monotonic time is distinct from OS event-generation time; this is not
  an end-to-end latency measurement. No zero-event trace proves task completion.
- Per-frame environment now reads actual Windows system color pairs through
  `GetSysColor`, checks support with `GetSysColorBrush`, and retains unavailable
  colors as null rather than assuming black. These values are OS facts, not proof
  the app used them. DPI/preferences, installed font inventory and JAB-reported
  font family remain different from physical rendered glyph/font binding.
- `windows_qualification.py` validates the exact full probe package, derives only
  fixed bounded cases, read-locks its EXE/DLL/runtime files on Windows, runs one
  explicit case with no console window, preserves raw outputs plus exit/timing
  receipts, and verifies built-in reason-specific oracles. It cannot launch the
  product or accept an arbitrary command from a suite manifest.

## Current tool-side closure list — all ten lanes

| Lane / authority | Available evidence | Still to implement / independently qualify |
| --- | --- | --- |
| visual | Original-size native GDI PNGs; existing exact comparator | Approved reference in the same native measurement space and actual renderer/environment; qualified protected acquisition |
| geometry | Native HWND/notification physical bounds; UIA/JAB bounds | Reviewed glyph/content/hit-target/native-DPI mapping; no automatic crops/scales |
| semantic | Exact Explorer UIA selector or actual JAB tree | Design-role/action/component normalization bound to the live state and real provider |
| tokens | Some JAB text attributes; OS system colors | Actual renderer-used token/paint values; source assertions are not measurements |
| content | v0.12 JAB TextInfo/Range/Selection raw UTF-16, separate from names | Real JAB content qualification, UIA TextPattern, rendered content/locale parity |
| assets | Read-locked package file set | Prove the live renderer used each bound asset/font, not merely that it shipped |
| interaction | Passive raw OS event records | Qualified invoked-action → observed-outcome trace for each frozen transition; no event-to-action inference |
| motion | v0.12 dense GDI acquisition; v0.13 raw DXGI output-present QPC and original ROI sequence | Native qualification plus product-paint correlation and easing/interruption/settle/reduced-motion producers/campaign |
| accessibility | Raw UIA/JAB, OS contrast facts | Actual approved screen-reader/version/task execution and observable results; keyboard/contrast is not AT |
| focus | Product Win32 events; v0.12 JAB virtual-focus endpoints and isSameObject tree binding | Continuous traversal, task correlation, origin restoration; Explorer focus separately attributed |
| compiled/runtime mapping | `jar-symbols --match` verifies a real JVM declaration and exact JAR | Unique component↔declared-symbol↔loaded bytecode/rendered-instance provenance; no source extension-name guessing |
| broker / enrollment | v0.12 pinned executable coordinator and ten-lane raw projection, plus existing raw signer protocol | Protected IPC/isolation, remaining measured producers, attested adapter integration, native qualification and independent enrollment |

None of the unfinished producers are completed by installing a root. The current
core's formal capture rejection remains unchanged. An unsigned `inspect` success
or a workbench case match must never be imported as release-authoritative evidence.

## Exact native procedure for the serial Windows operator

Only the consumer controls the one Windows VM. Use an ordinary non-elevated user
in its unlocked interactive session, an already authorized isolated QA app, and
the actual matching .NET 8 **Desktop Runtime**. The x64 JVM/JAB lane needs the x64
probe/DLL even on ARM64 Windows; the ARM64 package is a separate qualification,
not something an x64-emulated run proves.

Unpack the supplied **exact hash-verified** UIOS tool archive to a short fresh
path, e.g. `C:\Temp\uios011`. Do not overwrite an earlier package/results folder.
The examples below are PowerShell; `PY` is the actual installed Python 3.12+
executable. No execution-policy change, admin console, product replacement or
private-key transfer is needed. Set `PKG` to the matching architecture only.

For v0.12, run `windows_qualification.py preflight --package $PKG
--manifest-sha256 $PIN` first. It reads the pinned runtimeconfig and existing
architecture-matched Core + Desktop framework files; it never installs a runtime
or launches a probe. Optional `--dotnet-root` chooses one exact existing root with
no fallback. Otherwise discovery checks architecture-specific environment,
Windows registered locations, and the x64 subdirectory used on ARM64 Windows.
The inventory is not proof that the CLR starts or of protected runtime custody.

`run` repeats preflight and applies `DOTNET_DISABLE_GUI_ERRORS=1`, architecture-
specific `DOTNET_ROOT`, and same-minor stable `LatestPatch` **only to its child**.
It removes inherited .NET startup-hook/profiler/override variables; product and
operator environments are untouched. Missing prerequisites produce a bound
`runtime-preflight.json` and native-exit sentinel 78 without launching the probe;
`inspect` returns nonzero, never an expected stale-file/wrong-name pass. A failed
apphost after a successful inventory remains a startup failure with original
stderr. GUI suppression itself still requires qualification on the new launcher.

```powershell
$UIOS = 'C:\Temp\uios011'
$PY = '<actual absolute Python executable>'
$PKG = "$UIOS\assets\probes\win-x64"
$PIN = '<manifest SHA256 from the separate UIOS delivery handoff>'
$REQ = '<fresh already-prepared request for the current exact build/PID/HWND/state>'
& $PY "$UIOS\scripts\windows_qualification.py" prepare --package $PKG --manifest-sha256 $PIN --request $REQ --output 'C:\Temp\q011-a'
```

The request must come from normal `windows_evidence.py prepare` against the
immutable implementation plan and exact new package. If host-local review
attestation is needed, prepare on that authorized host and transfer only the
request/public artifacts, not the private local key. Rebuild/restart means a new
request and suite; do not reuse historical PIDs/HWNDs. A fresh nonce in the suite
does not make an old product binding fresh.

Run **one** chosen case at a time into a new output directory. The default
3-second preparation delay lets the operator foreground the authorized product
window or expose its tray item; no tool moves focus. Keep the captured rectangle
unobscured. The probe has a 30-second watchdog, the runner a 35-second child
timeout, plus at most 10 seconds explicit preparation delay. A timeout kills only
the newly launched probe, not the app. Keep failed outputs.

```powershell
& $PY "$UIOS\scripts\windows_qualification.py" run --package $PKG --manifest-sha256 $PIN --suite 'C:\Temp\q011-a' --case baseline --output 'C:\Temp\q011-baseline'
& $PY "$UIOS\scripts\windows_qualification.py" inspect --package $PKG --manifest-sha256 $PIN --suite 'C:\Temp\q011-a' --case baseline --output 'C:\Temp\q011-baseline'
```

Repeat with a fresh output and `--case stale-file`, `--case wrong-name` (tray
only), and `--case passive-events`. These are the fixed cases:

| Case | Native expectation | Oracle |
| --- | --- | --- |
| baseline | exit 0, original observation + frames | Request/package/producer/frame/selector bindings and complete diagnostics |
| stale-file | exit 1 | Exactly the intentionally stale package-file measurement error; not a desktop/JAB/path error |
| wrong-name | exit 1 | Complete Explorer search with zero exact identities, preserved `TrayMatchException`, sealed diagnostics and no secondary error; not any arbitrary nonzero exit |
| passive-events | exit 0, 5-second trace | Bound original event file, no overflow, both hooks removed, complete duration, unchanged producer identity; no task-pass inference |

`run` exit 0 means output collection completed, even for an expected native
negative. Always run `inspect`: it exits 1 when the **specific** behavior was not
observed. Its positive result is named `raw_case_behavior_matched`, while
`independent_qualification=pending`, `all_lane_broker_qualified=false` and all
release flags remain false. A collection hash is not a protected signature.

For the passive event case, first collect an idle trace without input. In a
separate authorized run, after `events.started` appears in the flushed diagnostic
log, the **operator** may perform the approved bounded Tab/Shift+Tab/return task.
Keep the actual task/script/results separately; the workbench neither directs
arbitrary actions nor certifies success. JAB virtual focus or AT may generate no
Win32 focus event: report that gap, do not relabel the HWND as the virtual node.

For contrast theme off/on/restore, the consumer explicitly selects each system
state and collects separate fresh state-bound baseline requests. Compare measured
`high_contrast` + `system_colors` with the approved successor design and actual
app pixels. The probe never toggles OS settings. Product color-pairing changes
need a new reviewed design/run; staged inheritance does not resolve old debt.

Return the entire new suite and each result directory (`request.json`,
`run.json`, `collection.json`, stdout/stderr, original `observed/*`), with the
tool archive/manifest pins and tested architecture. Host `inspect` can recheck
those originals without entering the VM; never edit or regenerate the raw files.

## Remaining human / independent authority steps

1. Owner approves the actual Windows-only delivery scope, new native design
   references/mappings, current candidate and explicit tasks. An already scoped
   staged parent keeps its former deferred scope/debt; see `capability-stages.md`.
2. Consumer performs real UIA/JAB and AT tasks in its serial VM, including actual
   high contrast off/on/restore. Report each capability separately. Do not use this
   four-case workbench as the full duplicate-label, occlusion, locked-desktop,
   PID replacement, architecture, JAB-lifetime, focus, motion or AT campaign.
3. UIOS engineering must still deliver the missing measured producers and their
   protected broker integration above. An owner cannot approve them into existence.
4. An actually independent reviewer qualifies those exact binaries/producers and
   their positive/negative native behavior, verifies custody/isolation, and only
   then the owner operates the pre-existing authority and distinct real roles.
   No new root, aliases of the implementing agent, or automated human approval.
5. Bind the final new candidate, verify every delivered cell/lane, independent
   fidelity review, real human tasks and rejection in the actual publish path.
   macOS/Linux deferred remain unaccepted even if Windows eventually qualifies.

Primary API checks (2026-09-10): [WinEvent registration and message loop](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setwineventhook),
[same-thread hook removal](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-unhookwinevent),
[system color values and Windows contrast pairings](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getsyscolor).
Runtime checks: [architecture-specific roots and GUI error suppression](https://learn.microsoft.com/en-us/dotnet/core/tools/dotnet-environment-variables),
[Windows ARM64/x64 installation layout](https://learn.microsoft.com/en-us/dotnet/core/install/windows).
