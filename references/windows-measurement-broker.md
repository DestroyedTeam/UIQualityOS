# Windows raw measurement coordinator (v0.12/v0.13 candidates)

For the distinct source-only v0.14 JAB callback/focus/text producer, read
[Windows JAB trace](windows-jab-trace.md). It captures no pixels, remains native-unqualified,
and does not resolve physical font/glyph/resource, AT, lifetime or release gaps.

This increment contains executable producers and orchestration, not an owner
checklist. It is still **not** the protected OS release broker. No signing role,
root, frozen design, product source, input, clipboard, AT configuration or live
VM is changed by preparing this tool. A successful raw result cannot satisfy the
core's v0.5 attested-capture requirement or remove its current release rejection.

## Actual new producers

**Distinct DXGI output-present timeline (v0.13):** see
`windows-presentation.md`. `--presentation-duration-ms` selects a native
Desktop Duplication backend, not GDI with renamed timestamps. It retains first
frames, timeouts, QPC present/mouse times, original measured-ROI pixels and native
update metadata; the inspector recomputes freshness classes without asserting
product paint. It uses a separate v0.13 request/job/projection. Changed binaries
are not qualified by the earlier 0.11 campaign or by host tests.

**JAB text and virtual focus:** the packaged bridge is queried through
`getAccessibleTextInfo`, `getAccessibleTextRange`,
`getAccessibleTextSelectionInfo`, `getAccessibleContextWithFocus`, and
`isSameObject`. Text/range/selection retain original UTF-16LE bytes and status;
name/description are not substitutes. Negative/invalid indices, unavailable
exports, failed calls, truncation, foreign VM IDs, and budget exhaustion stay
explicit. Selection `-1/-1` is unavailable, not invented “no selection”.
The before-focus object is compared to actual tree objects, with before/after
endpoints; numeric JOBJECT handles alone do not establish equality. A FALSE
isSameObject means different **or** unavailable, not a proved task transition.

Budgets: 8 seconds and 8192 query calls per tree, 2000 nodes, depth 40,
128 text nodes and 32768 UTF-16 buffer units. Query budgets do not preempt a
blocked native call; the outer process watchdog still bounds it. Text and
selection are sequential calls, not an atomic snapshot. Partial text/focus stays
partial; neither it nor a complete tree proves NVDA speech or AT task success.

**Dense original frames:** pass both `--motion-fps 30` (or 60) and
`--motion-duration-ms 1000..5000` to the normal `windows_evidence.py prepare`
command, with `--samples 1`. This creates a v0.12 request; optional passive event
duration may be null. One semantic snapshot is followed by the timed pixel loop;
semantics and dense pixels are not claimed temporally coincident. Every original
PNG carries QPC acquisition start/end/due times, bounds, byte count and SHA256.
The full requested window is covered even at fractional frame boundaries.

Limits are 301 frames, 16 MiB per PNG, 128 MiB total, at most 16,777,216 pixels
per frame. The producer never downsizes to fit. Position/occlusion/desktop and
process identity are checked, output is create-new, and original incomplete
`motion.json` survives ordinary producer failure. The 30-second process watchdog
can leave only a prefix; that is not a completed trace. GDI capture/PNG encoding
latency can miss the requested cadence: the inspector derives **actual** cadence,
lateness and gaps from original timestamps instead of declaring 60 fps. These
are acquisition intervals, not compositor presentation or easing measurements.

## Working coordinator interface

Use a fresh request derived from the immutable implementation plan and actual
current build/PID/HWND. The product task continues to own the serial Windows
queue. The coordinator never foregrounds or launches the product.

```powershell
# $UIOS/$PKG/$PIN identify the newly hash-verified candidate, not an older ZIP.
# $REQ is prepared by windows_evidence.py with the real current binding.
& $PY "$UIOS\scripts\windows_broker.py" prepare --package $PKG --manifest-sha256 $PIN --request $REQ --output 'C:\Temp\broker012-job'
# Preserve the returned job_sha256 outside the mutable job directory.
$JOBPIN = '<exact returned job SHA256>'
& $PY "$UIOS\scripts\windows_broker.py" collect --package $PKG --manifest-sha256 $PIN --job 'C:\Temp\broker012-job' --job-sha256 $JOBPIN --output 'C:\Temp\broker012-result'
& $PY "$UIOS\scripts\windows_broker.py" inspect --package $PKG --manifest-sha256 $PIN --job 'C:\Temp\broker012-job' --job-sha256 $JOBPIN --output 'C:\Temp\broker012-result'
```

`prepare` fixes the only permitted producer, complete ten-lane registry, exact
package, source and derived capture request (new nonce, unchanged design/build
bindings). `collect` actually invokes that pinned EXE via the read-locked,
non-elevated runtime-preflight runner; there is no arbitrary command hook or
caller-supplied pass field. It preserves `native/` raw collection and writes a
separate `broker-measurements.json`. `inspect` rechecks original package/request/
collection/producers/PNG/diagnostic/event/motion/presentation bindings, recomputes all lane
projections, and rejects an edited stored projection. Missing or partial raw
facts cannot be compensated by other lanes. Collection is not a task driver.

The `uios.windows-lane-measurements/v0.12` (or presentation-enabled `/v0.13`) API always emits visual, geometry,
semantic, tokens, content, assets, interaction, motion, accessibility and focus.
Each field has original-file SHA and JSON-pointer provenance. Actual acquired
fields are in `measurements`; non-substituting facts such as OS colors, action
availability, accessible names, and on-disk assets are in `context_only` when
they do not measure that lane's claim. Every lane retains
`comparison_performed=false`, `lane_acceptance=false`, and concrete missing
engineering. Raw names do not become full content; source tokens do not become
paint values; inventory does not become renderer provenance; idle callbacks do
not become performed actions; a virtual-focus endpoint does not become a full
traversal. The core capture/release checker is intentionally unchanged.

## Minimum remaining engineering, not approval substitutes

1. **Renderer provenance:** implement actual loaded/rendered resource, glyph/
   physical-font and paint/token measurement, with live instance and build
   binding. Source declarations or package hashes alone are insufficient.
2. **Task/AT observation:** implement continuous virtual-focus and actual
   invoked-action/outcome correlation, plus NVDA speech/task evidence; add UIA
   TextPattern when the target needs it. No handwritten task-pass boolean.
3. **Presentation/motion analysis:** v0.13 implements raw DXGI output-present QPC
   acquisition, still awaiting native qualification. Product-paint causality,
   duration/easing, interruption and reduced-motion scenario producers remain
   missing; neither dense GDI nor an output timestamp is their substitute.
4. **Protected broker:** isolate the measured coordinator/IPC and signer custody,
   bind producer/runtime/cell roots, then integrate the v0.5 adapter transport
   with independently enrolled roles. Never wrap the current caller-writable
   JSON in a generic signature and remove the core guard.
5. **Qualify actual native paths:** positive/negative JAB lifetime/content/focus,
   nonempty WinEvent callbacks, dense capture cadence/budgets, missing-runtime
   no-GUI behavior, real AT tasks and cross-architecture variants. Independently
   review exact binaries, not source build output. Then run every frozen product
   cell/lane and verify actual publish-path rejection.

Steps 1–4 still need code beyond the raw producers described above. Step 5 needs original native execution and independent
review; none is satisfied by root installation or an owner checkbox. Changes in
product design still require a new legal design/review/freeze, not edits to old
capability debt or a new baseline copied from runtime.

Primary API checks (2026-09-10): [OpenJDK JAB exports](https://github.com/openjdk/jdk/blob/master/src/jdk.accessibility/windows/native/include/bridge/AccessBridgeCalls.h),
[JAB text range implementation](https://github.com/openjdk/jdk/blob/master/src/jdk.accessibility/windows/classes/com/sun/java/accessibility/internal/AccessBridge.java),
[UIA coordinate space](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-screenscaling),
[Windows high-resolution timing](https://learn.microsoft.com/en-us/windows/win32/sysinfo/acquiring-high-resolution-time-stamps).
