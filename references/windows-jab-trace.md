# Windows JAB callback and text-source candidate v0.14

This is a standalone raw producer, **not installed or Windows-qualified**.
Old v0.11 qualification and v0.13 cross-build evidence do not qualify this binary.
It takes no GDI/DXGI screenshots; pictures, HWND focus, logical font families and
callbacks cannot substitute for product paint or actual AT task results.

## Actual implementation

- Load only the exact read-locked bridge DLL in the measured product build. Bind
  PID/start time/executable, target HWND and package before/after. An overlapped
  or background semantic target is not an unobscured-pixel assertion. No product
  launch, input, clipboard, focus setting, action invocation, root or elevation.
- On the DLL initialization/message-pump thread, subscribe to real FocusGained,
  FocusLost, PropertyActiveDescendentChange, PropertyCaretChange,
  PropertyTextChange and PropertySelectionChange callbacks; keep delegates rooted.
  Receipt QPC is not Java event-generation time or action latency. OpenJDK may
  synthesize focus events for menu selection.
- Queue bounded scalar callback arguments without querying Java in callbacks.
  Afterwards bind each source/old/new object independently by VM,
  `getTopLevelObject`, `getHWNDFromAccessibleContext` and `isSameObject`.
  Foreign VMs are not queried. Detached/unavailable objects are not replaced with
  an earlier target. Release every acquired nonzero reference; never deduplicate
  equal JOBJECT64 numbers or equate them with stable Java object identity.
- Sample `getAccessibleContextWithFocus` at nominal 250 ms, recording actual QPC
  and retained-reference `isSameObject` results. Sampling can miss transitions;
  callbacks may be delayed/missing. Neither proves complete traversal/restoration.
  Each sample binds its actual native call ID/start QPC and completion record.
  Completion requires the first/last start and adjacent starts to cover the
  requested window within a fixed 500 ms gap budget; samples cannot start or
  finish after its deadline. Pump/provider overruns remain failed/partial traces,
  not a complete window merely because elapsed time exceeded the request.
- For a bound text-capable focused object, query TextInfo, attributes and
  `getAccessibleTextRect` at index 0 and a distinct valid caret. These are UTF-16
  indices, not glyph indices. Preserve font-family UTF-16 bytes and raw rectangles.
  Width 0 may be a valid newline; negative dimensions remain unavailable.
- Flush `call_begin` before entering native code. FALSE, missing exports, partial
  text, changed counts/caret, target loss and hung calls remain observable.
  `diagnose` preserves the primary native failure even if the journal is partial
  or malformed. Complete parsing is separate from successful native read results;
  provider read failures cannot create a positive raw baseline case.
  Text outcomes are recomputed from the original API BOOLs, count/caret/post-read
  facts and character rectangle dimensions; a changed summary status cannot
  override a failed read. The visual comparator rejects this no-pixel profile and
  all empty frame sets instead of treating an empty comparison as a pass.

Public JAB BOOL TRUE is not a universal semantic-success oracle: some public
functions discard the Java-side BOOL and return TRUE after IPC. Native package
fields may still be unavailable/invalid. Query pairs are not atomic; unchanged
count/caret does not prove unchanged text/style. Character rectangles are
provider screen coordinates, not qualified physical DPI coordinates or ink bounds.

## Bounds and teardown

1000–5000 ms, 64 callbacks, 512 non-cleanup API calls, 2048 journal records, 4 MiB.
A returned call exceeding 1000 ms fails the soft budget; an unreturned call is
still bounded by the existing 30-second probe / 35-second runner watchdog.
Cleanup runs despite query-budget exhaustion. Overflow/I/O/cleanup never pass.
If the journal is full/closed, release-only draining still attempts every owned
reference already delivered, and failed terminal logging preserves the original
native exception. This is a delivered-reference cleanup attempt, not a JVM ACK.

At cutoff, keep callbacks active for bounded release-only pumping, then invoke
setter(NULL), release retained references and unload. Public JAB has no cross-JVM
stop-and-drain acknowledgment; late native packages after NULL can lose their
delivered-reference callback. `releaseJavaObject` is also void with no JVM ACK.
Always retain `upstream_queue_drained_verified=false` and
`global_reference_cleanup_verified=false`. Repeated native trials need separate
lifetime/leak qualification. Do not import internal C++ member methods as guessed
one-argument Cdecl notification-removal exports.

## Isolated use

Use the existing immutable `windows_evidence.py prepare` arguments for the actual
current build/window, adding:

```text
--provider jab --bridge <actual-build-relative-bridge.dll> --samples 1
--jab-duration-ms 1000
```

Do not mix WinEvent, GDI-motion, DXGI-presentation or `--font-file` options.
`interval_ms` remains legacy image-sampling metadata, not this profile's poll
control. The journal records its own fixed nominal cadence. Output explicitly has
`capture_kind=jab_trace_no_pixels`, empty frames and no font-file inventory.
The frozen selector map is bound for provenance but `selector_coverage_checked=false`.

Exact-package `windows_qualification.py` / `windows_broker.py` accept isolated
v0.14 baseline/stale-file runs. A derived passive-events case removes JAB options
and is explicitly separate v0.11 Win32 acquisition, not JAB qualification.
The coordinator references the journal as raw focus/interaction and context-only
semantic/geometry/token/content/AT data. Visual remains unavailable; every lane
acceptance stays false. Preparing requests does not authorize product/VM actions.
Consumers own serial native trials and verify fresh manifest/EXE/DLL hashes.
Do not replace the installed stable plugin.

## Remaining delivery work

| Lane | New raw evidence | Still missing |
|---|---|---|
| Focus / interaction | Callbacks, object mapping attempts and sampled virtual focus | Action/outcome/origin restoration, complete delivery, actual task qualification |
| Typography / geometry | Family/size at sampled UTF-16 positions; character rectangles | Physical font files, shaped glyph/fallback runs, ink bounds, DPI/paint provenance |
| Assets | Existing on-disk package binding only | Renderer-used image/icon/font/resource identity and frame/state linkage |
| Accessibility | Provider callbacks/context only | NVDA speech/virtual cursor, real tasks, JAB stall/fast-path qualification |
| Visual / motion | None in this profile | Qualified captures, frozen design comparison and native motion producers |
| Release | None | Protected IPC/custody/independent roles, v0.5 transport, complete frozen matrix, real publish rejection |

Physical font/glyph/resource provenance needs a renderer-side adapter bound to
the loaded resource and actual draw/state. Class strings, OS font inventories,
screenshots or root installation cannot supply that evidence. Product-side
instrumentation is outside this source-only authorization. A substitution of
approved fonts/resources or visual/interaction behavior needs a new design
decision/review/freeze, never old-baseline edits or status-only capability closure.
Pure measurement work is not redesign authorization. All unresolved/deferred
lanes and targets remain intact.

## Primary API pin

OpenJDK jdk-21+35, `890adb6410dab4606a4f26a942aed02fb2f55387`:
[callbacks](https://github.com/openjdk/jdk/blob/890adb6410dab4606a4f26a942aed02fb2f55387/src/jdk.accessibility/windows/native/include/bridge/AccessBridgeCallbacks.h),
[public calls](https://github.com/openjdk/jdk/blob/890adb6410dab4606a4f26a942aed02fb2f55387/src/jdk.accessibility/windows/native/include/bridge/AccessBridgeCalls.h),
[Windows bridge](https://github.com/openjdk/jdk/blob/890adb6410dab4606a4f26a942aed02fb2f55387/src/jdk.accessibility/windows/native/libwindowsaccessbridge/WinAccessBridge.cpp),
[Java bridge](https://github.com/openjdk/jdk/blob/890adb6410dab4606a4f26a942aed02fb2f55387/src/jdk.accessibility/windows/native/libjavaaccessbridge/JavaAccessBridge.cpp).

Host ABI/layout, managed mocks and cross-builds are not native Windows callback,
DLL-export, runtime compatibility or lifetime qualification.
