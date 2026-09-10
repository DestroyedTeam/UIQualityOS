# Windows output-present producer — v0.13 candidate

This is executable **raw acquisition**, not a qualified release broker. It adds
`DesktopDuplication.cs` + `PresentationSampler.cs`, a strict original-byte
inspector, and a pinned broker job route. No installation or Windows native
qualification is implied by the candidate build or host tests. The installed
0.10.4 and earlier qualification archives are not replaced.

## Why this backend is separate

A foreground HWND can change while GDI still returns an older raster. Repeating
GDI, sleeping a fixed number of milliseconds, or receiving one plausible PNG
cannot prove that the product rendered its current state.

v0.13 reads DXGI Desktop Duplication, not GDI re-labelled as presentation data:

- `CreateDXGIFactory1` → complete, bounded adapter/output enumeration → exactly
  one attached containing output → D3D11 device on that same adapter →
  `IDXGIOutput1.DuplicateOutput`.
- Every `AcquireNextFrame` result retains its native HRESULT, QPC interval,
  `LastPresentTime`, `LastMouseUpdateTime`, accumulated-frame count, coalescing,
  protected-content marker, and dirty/move rectangles. Native metadata coordinates
  are unrotated output-local physical pixels.
- Original measured HWND/notification ROI is copied with native
  `CopySubresourceRegion` and staging `Map`, respecting `RowPitch`. No design-fit
  crop, resize, scale, cursor overlay, forced repaint, input injection or
  reference/golden-image replacement occurs. The PNG keeps native B/G/R channels;
  the unused desktop alpha channel is omitted, not treated as product opacity.
- Every acquired raster, including the first, cached/pre-barrier and pointer-only
  frames, is retained in sequence. Timeouts never reuse a prior PNG. No best-frame
  selection or GDI fallback hides a failure.
- Request hash, live process identity, native target bounds, unobscured rectangle,
  output identity/topology and pre/post foreground metadata remain bound. The
  separate initial GDI/semantic snapshot is **not temporally coincident** and its
  freshness remains unmeasured.

## Freshness is not product paint

After duplication is opened and target identity is rechecked, the sampler records
one QPC barrier. The inspector recomputes these classes from native values:

| Raw observation | Class / permitted conclusion |
| --- | --- |
| LastPresentTime = 0 | `no_desktop_image_update`; mouse-only acquisition is not a fresh raster update |
| Nonzero LastPresentTime ≤ barrier | `pre_barrier_desktop_image`; keep it, do not silently discard the first frame |
| LastPresentTime > barrier and > previous nonzero present | `post_barrier_output_update`; an output bitmap update was observed |
| Repeated/nonadvancing post-barrier timestamp | `nonadvancing_output_timestamp`; not another distinct present |
| Only timeouts | No new output update observed; neither current product paint nor app-render lag is established |

Even a new output timestamp and dirty/move intersection with the target **do not
prove product paint or action completion**. Another window, cursor, coalesced
region, driver/color conversion or async rendering can confound inference.
`capture_stale_vs_app_render_lag` therefore stays `undetermined`,
`product_paint_verified=false`, and all formal release/parity fields stay false.
This increment supplies the missing native output timeline; it does not claim to
have solved renderer/action causality. No numeric visual score can substitute.

## Bounded behavior and preserved failures

- One semantic snapshot; 1000–5000 ms presentation window; 1–301 raster budget
  (default 301); 512 attempts maximum. The full window must finish. Exhausting a
  frame/attempt budget early is an error, not a shortened successful run.
- Polls use a minimum `ceil(QPC frequency / 60)` start interval, not the erroneous
  16 ms / 62.5 Hz approximation that would exhaust 301 frames before five seconds.
  `AccumulatedFrames > 1`
  explicitly exposes unobserved intermediate updates. Do not infer refresh-rate,
  animation-easing or all-frame coverage from the sampling count.
- Each attempt must start before the active capture deadline. The actual loop-end
  QPC must reach that boundary, and start/inter-attempt/tail observation gaps must
  remain within the fixed 100 ms producer budget. A complete flag or later final
  timestamp cannot compensate for an omitted tail or an after-window acquisition.
- Every Acquire uses a finite wait ≤50 ms. GPU Map uses DO_NOT_WAIT with a bounded
  retry deadline of at most 250 ms; observer `Flush` only submits its GPU copy.
  Other COM/driver calls may stall: the existing 30-second probe watchdog and
  35-second runner timeout remain necessary. They terminate only the probe child.
- 16 MiB PNG/frame, 128 MiB PNGs/run, 16,777,216 ROI pixels, 32 KiB native
  metadata/frame and 256 KiB metadata/run. Never downsample to fit the budget.
- Rotation/unspecified rotation, ambiguous/mirrored or cross-output ROI,
  topology/output changes, protected-content masking, access loss, malformed
  metadata and readback/release failures remain errors. No same-record reopen
  changes the capture epoch. COM interfaces, mapped staging data and acquired
  frames have bounded ownership and cleanup paths.
- A failed producer retains `presentation.json` with incomplete/error status,
  prior PNGs, the available failing attempt metadata, and the primary error.
  An expected-positive qualification failure is returned as
  `native_observation_unavailable`, not replaced with a missing-file exception
  or counted as a successful negative test.

## Consumer procedure — serial queue only

Use fresh immutable requests from normal `windows_evidence.py prepare` for the
current build/PID/HWND/cell. Add `--presentation-duration-ms 1000` (optionally
`--presentation-max-frames 301`) to that command and keep `--samples 1`. Do not
supply `--motion-fps` or `--motion-duration-ms`: v0.12 GDI motion and v0.13 DXGI
presentation are separate requests, not interchangeable timelines. Optional
`--event-duration-ms` remains a distinct passive event observation.

The resulting request uses `uios.windows-probe-request/v0.13` with
`presentation_capture: {duration_ms, max_frames}`. It is bound to the new candidate
package, not the installed 0.10.4 or previously exercised 0.11 binary.

Then use the existing `windows_broker.py prepare → collect → inspect` commands in
`windows-measurement-broker.md`, with the new exact manifest SHA, new job/output
paths and the existing architecture-matched Desktop Runtime. `prepare` emits a
v0.13 pinned job; `collect` executes only its pinned probe. It cannot install a
runtime, launch the product, execute arbitrary commands, sign evidence or enroll
roles. Only the consumer may schedule actual Windows execution.

Keep all `native/observed/present-*.png`, `presentation.json`, initial GDI snapshot,
events/semantics, diagnostics, runtime preflight, source/derived requests, native
run and collection manifests. The strict inspector recomputes QPC classes,
rectangles/ROI intersections and file hashes; it does not trust caller pass fields.
The broker exposes both separate visual inputs and the presentation reference in
the motion lane without declaring any lane accepted. A host can inspect transported
bytes without rerunning Windows; raw-byte review is not native qualification.

## Still required

1. Exact changed binaries need independent **Windows native** qualification:
   present/idle/pointer/cached-first scenarios, nonempty updates, GDI discrepancy,
   one/negative-origin/multiple/rotated outputs, access loss/occlusion/resize,
   protected/readback/budget/cleanup negatives, appropriate x64/ARM64 execution.
   Previous 0.11 tray cases do not qualify this code.
2. Renderer-used resource/physical-font/glyph/paint provenance and current-state
   causality. OS colors, package inventory or fresh output pixels are not it.
3. Continuous action/virtual-focus/AT speech and observed target outcomes, including
   product-reported JAB stalls and fast action paths. No slow successful retry
   erases an earlier failure.
4. Animation semantics/easing/duration/interruption/reduced-motion measurement;
   output timestamps alone are not a complete motion producer.
5. Protected IPC/coordinator and signer custody, independently enrolled roles,
   v0.5 transport, complete frozen-cell comparisons and actual publish-path
   rejection. No owner-root installation substitutes for missing code.

## Primary implementation references

- [AcquireNextFrame](https://learn.microsoft.com/en-us/windows/win32/api/dxgi1_2/nf-dxgi1_2-idxgioutputduplication-acquirenextframe)
- [DXGI_OUTDUPL_FRAME_INFO](https://learn.microsoft.com/en-us/windows/win32/api/dxgi1_2/ns-dxgi1_2-dxgi_outdupl_frame_info)
- [DuplicateOutput](https://learn.microsoft.com/en-us/windows/win32/api/dxgi1_2/nf-dxgi1_2-idxgioutput1-duplicateoutput)
- [D3D11 Map](https://learn.microsoft.com/en-us/windows/win32/api/d3d11/nf-d3d11-id3d11devicecontext-map)
- [Pinned Microsoft SDK headers](https://github.com/microsoft/win32metadata/tree/29896383c51d9dd6a2ea0ec6304d095baca9418c/generation/WinSDK/RecompiledIdlHeaders)

SDK slots and Windows layouts were independently audited with pinned headers and
cross-target compile-only assertions. Those checks and .NET host mocks are not
Windows CLR/COM/DXGI/driver runtime evidence.
