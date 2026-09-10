using System.Runtime.InteropServices;
using System.Text.Json.Nodes;

internal static class PresentationTests
{
    sealed class FakeSource : IPresentationSource
    {
        internal long Now = 1000; internal int Calls, FailAt = -1, GeneratedFrames = 4; internal bool Disposed, IdleOnly;
        public JsonObject Description { get; } = new() { ["fixture_only"] = true };
        public JsonObject LastAttempt { get; private set; } = new();
        public byte[]? ReadNext(uint timeoutMs, long deadlineQpc)
        {
            long begin = Now; bool frame = !IdleOnly && Calls < GeneratedFrames; Now += frame ? 2 : Math.Max(1, timeoutMs);
            LastAttempt = new JsonObject { ["kind"] = frame ? "frame" : "timeout", ["acquire_start_qpc"] = begin,
                ["acquire_end_qpc"] = Now, ["acquire_hresult"] = frame ? 0 : DxgiInterop.WaitTimeout,
                ["frame_info"] = null, ["dirty_rects"] = null, ["move_rects"] = null, ["copy_end_qpc"] = null,
                ["release_frame_hresult"] = null, ["row_pitch"] = null, ["map_attempts"] = 0 };
            if (frame)
            {
                var info = new DxgiInterop.FrameInfo { LastPresentTime = Calls == 0 ? 900 : Calls == 1 ? Now - 1 : Calls == 2 ? 0 : Calls == 3 ? 1017 : Now - 1,
                    LastMouseUpdateTime = Calls == 2 ? Now : 0, AccumulatedFrames = Calls == 2 ? 0u : 1u };
                LastAttempt["frame_info"] = PresentationPolicy.Frame(info); LastAttempt["dirty_rects"] = new JsonArray(); LastAttempt["move_rects"] = new JsonArray();
                LastAttempt["copy_end_qpc"] = ++Now; LastAttempt["release_frame_hresult"] = 0; LastAttempt["row_pitch"] = 4; LastAttempt["map_attempts"] = 1;
            }
            Calls++;
            if (Calls == FailAt) throw new COMException("fixture access lost", unchecked((int)0x887A0026));
            return frame ? new byte[] { 1, 2, 3, 255 } : null;
        }
        public void Dispose() { Disposed = true; }
    }

    internal static int Run(string root)
    {
        int checks = 0;
        void Check(bool condition) { if (!condition) throw new Exception("presentation host fixture regression"); checks++; }
        void Reject(Action action) { bool rejected = false; try { action(); } catch (IOException) { rejected = true; } Check(rejected); }
        foreach (var (type, size) in new[] { (typeof(DxgiInterop.OutputDesc), 96), (typeof(DxgiInterop.ModeDesc), 28),
            (typeof(DxgiInterop.DuplicationDesc), 36), (typeof(DxgiInterop.PointerPosition), 12), (typeof(DxgiInterop.FrameInfo), 48),
            (typeof(DxgiInterop.MoveRect), 24), (typeof(DxgiInterop.TextureDesc), 44), (typeof(DxgiInterop.Mapped), 16),
            (typeof(DxgiInterop.Box), 24), (typeof(DxgiInterop.AdapterDesc), 312) }) Check(Marshal.SizeOf(type) == size);
        Check(Marshal.OffsetOf<DxgiInterop.FrameInfo>("PointerPosition").ToInt32() == 28);
        Check(Marshal.OffsetOf<DxgiInterop.FrameInfo>("TotalMetadataBufferSize").ToInt32() == 40);
        Check(Marshal.OffsetOf<DxgiInterop.OutputDesc>("Monitor").ToInt32() == 88);
        Check(Marshal.OffsetOf<DxgiInterop.AdapterDesc>("LuidLow").ToInt32() == 296);
        foreach (var type in new[] { typeof(DxgiInterop.GetDuplicationDesc), typeof(DxgiInterop.GetTextureDesc), typeof(DxgiInterop.CopyRegion), typeof(DxgiInterop.Unmap) })
            Check(type.GetMethod("Invoke")!.ReturnType == typeof(void));
        foreach (var type in new[] { typeof(DxgiInterop.Acquire), typeof(DxgiInterop.GetOutputDesc), typeof(DxgiInterop.Map), typeof(DxgiInterop.ReleaseFrame) })
            Check(type.GetMethod("Invoke")!.ReturnType == typeof(int));
        var info = new DxgiInterop.FrameInfo { LastPresentTime = 999, AccumulatedFrames = 1 };
        Check(PresentationPolicy.Freshness(info, 1000, 0, 1010) == "pre_barrier_desktop_image");
        info.LastPresentTime = 1000; Check(PresentationPolicy.Freshness(info, 1000, 0, 1010) == "pre_barrier_desktop_image");
        info.LastPresentTime = 1001; Check(PresentationPolicy.Freshness(info, 1000, 0, 1010) == "post_barrier_output_update");
        Check(PresentationPolicy.Freshness(info, 1000, 1001, 1010) == "nonadvancing_output_timestamp");
        info.LastPresentTime = 0; info.AccumulatedFrames = 0; info.LastMouseUpdateTime = 1009;
        Check(PresentationPolicy.Freshness(info, 1000, 1001, 1010) == "no_desktop_image_update");
        info.AccumulatedFrames = 1; Reject(() => PresentationPolicy.Freshness(info, 1000, 0, 1010));
        info.AccumulatedFrames = 0; info.LastPresentTime = 1011; Reject(() => PresentationPolicy.Freshness(info, 1000, 0, 1010));
        info.LastPresentTime = -1; Reject(() => PresentationPolicy.Freshness(info, 1000, 0, 1010));
        info.LastPresentTime = 1001; Reject(() => PresentationPolicy.Freshness(info, 1000, 0, 1010));
        info.LastPresentTime = 1001; info.ProtectedContentMaskedOut = 1; Reject(() => PresentationPolicy.Freshness(info, 1000, 0, 1010));
        var target = new DxgiInterop.Rect { L = -100, T = 10, R = -50, B = 20 };
        var output = new DxgiInterop.OutputDesc { AttachedToDesktop = 1, Monitor = 42, Rotation = 1,
            DesktopCoordinates = new DxgiInterop.Rect { L = -1920, R = 0, B = 1080 } };
        var duplication = new DxgiInterop.DuplicationDesc { Rotation = 1, ModeDesc = new DxgiInterop.ModeDesc { Width = 1920, Height = 1080, Format = 87 } };
        PresentationPolicy.CheckOutput(output, duplication, target); checks++;
        duplication.Rotation = 2; Reject(() => PresentationPolicy.CheckOutput(output, duplication, target)); duplication.Rotation = 1;
        duplication.ModeDesc.Format = 28; Reject(() => PresentationPolicy.CheckOutput(output, duplication, target)); duplication.ModeDesc.Format = 87;
        target.R = 50; Reject(() => PresentationPolicy.CheckOutput(output, duplication, target));

        Check(PresentationPolicy.MinimumStartGap(1000) == 17); Check(PresentationPolicy.MinimumStartGap(10_000_000) == 166667);
        Reject(() => PresentationPolicy.CheckAttemptWindow(1000, 1101, 2000, 1000));
        Reject(() => PresentationPolicy.CheckAttemptWindow(1900, 2000, 2000, 1000));
        Reject(() => PresentationPolicy.CheckWindowTail(1250, 2000, 2000, 1000, 5));
        Reject(() => PresentationPolicy.CheckWindowTail(1950, 1999, 2000, 1000, 5));
        JsonObject Request(int max = 301, int duration = 1000) => new() { ["samples"] = 1, ["presentation_capture"] = new JsonObject { ["duration_ms"] = duration, ["max_frames"] = max } };
        Check(PresentationPolicy.Spec(Request()) == (1000, 301));
        Reject(() => PresentationPolicy.Spec(Request(302))); Reject(() => PresentationPolicy.Spec(Request(0)));
        var invalid = Request(); invalid["samples"] = 2; Reject(() => PresentationPolicy.Spec(invalid));
        JsonObject Capture(string name, FakeSource source, int limit = 301, Action? targetCheck = null, bool expectFailure = false, int duration = 1000)
        {
            string folder = Path.Combine(root, name); Directory.CreateDirectory(folder);
            using var diagnostics = new ProbeDiagnostics(folder); bool failed = false;
            try
            {
                var reference = PresentationSampler.Capture(Request(limit, duration), folder, 123, 42,
                    new JsonObject { ["x"] = 0, ["y"] = 0, ["width"] = 1, ["height"] = 1 }, () => source, targetCheck ?? (() => { }),
                    () => new JsonObject { ["hwnd"] = 42L, ["pid"] = 123u }, (pixels, w, h) => pixels,
                    diagnostics, () => source.Now, ms => source.Now += ms, 1000);
                Check(reference["sha256"]!.GetValue<string>() == Canonical.Sha(File.ReadAllBytes(Path.Combine(folder, "presentation.json"))));
            }
            catch (Exception e) when (e is IOException or COMException) { failed = true; }
            Check(failed == expectFailure); Check(source.Disposed);
            var record = Canonical.Load(Path.Combine(folder, "presentation.json"));
            Check(record["complete"]!.GetValue<bool>() == !expectFailure);
            foreach (var flag in new[] { "product_paint_verified", "release_authoritative", "machine_parity_passed", "release_eligible", "input_injected" }) Check(record[flag]!.GetValue<bool>() == false);
            Check(record["capture_stale_vs_app_render_lag"]!.GetValue<string>() == "undetermined");
            return record;
        }
        var good = Capture("present-good", new FakeSource());
        var attempts = good["attempts"]!.AsArray(); Check(attempts.Count > 4);
        Check(attempts[0]!["image_update_class"]!.GetValue<string>() == "pre_barrier_desktop_image");
        Check(attempts[1]!["image_update_class"]!.GetValue<string>() == "post_barrier_output_update");
        Check(attempts[2]!["image_update_class"]!.GetValue<string>() == "no_desktop_image_update");
        Check(attempts[3]!["image_update_class"]!.GetValue<string>() == "nonadvancing_output_timestamp");
        Check(attempts[4]!["frame_path"] == null);
        var idle = Capture("present-idle", new FakeSource { IdleOnly = true });
        Check(idle["attempts"]!.AsArray().All(a => a!["kind"]!.GetValue<string>() == "timeout"));
        var cap = Capture("present-cap", new FakeSource(), 1, expectFailure: true);
        Check(cap["attempts"]!.AsArray().Count == 1); Check(File.Exists(Path.Combine(root, "present-cap", "present-0000.png")));
        var lost = Capture("present-lost", new FakeSource { FailAt = 2 }, expectFailure: true);
        Check(lost["attempts"]!.AsArray().Count == 2); Check(lost["error"]!["hresult"]!.GetValue<int>() == unchecked((int)0x887A0026));
        int targetCalls = 0;
        var changed = Capture("present-target-change", new FakeSource(), targetCheck: () => { if (++targetCalls == 4) throw new IOException("target changed"); }, expectFailure: true);
        Check(changed["attempts"]!.AsArray().Count == 1); Check(File.Exists(Path.Combine(root, "present-target-change", "present-0000.png")));
        var continuous = Capture("present-continuous-5000", new FakeSource { GeneratedFrames = 1000 }, duration: 5000);
        Check(continuous["qpc_loop_end"]!.GetValue<long>() >= 6000);
        Check(continuous["attempts"]!.AsArray().Count is >= 290 and <= 301);
        int delayedCalls = 0; var delayedSource = new FakeSource();
        var delayed = Capture("present-gap", delayedSource, targetCheck: () => { if (++delayedCalls == 3) delayedSource.Now += 200; }, expectFailure: true);
        Check(delayed["error"]!["message"]!.GetValue<string>().Contains("observation gap"));
        return checks;
    }
}
