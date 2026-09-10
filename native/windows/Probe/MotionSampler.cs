using System.Diagnostics;
using System.Runtime.ExceptionServices;
using System.Text.Json.Nodes;

internal static class MotionSampler
{
    // Dense original-size acquisition, not inferred easing or action acceptance.
    // Semantic providers are NOT called inside the timed frame loop.
    internal static JsonObject Capture(JsonObject request, string output, int pid, nint host, Desktop.Rect bounds,
        Func<Desktop.Rect> remeasure, Action checkIdentity, ProbeDiagnostics diagnostics)
    {
        var spec = request["motion_capture"]!.AsObject(); Canonical.Keys(spec, "target_fps", "duration_ms");
        int fps = spec["target_fps"]!.GetValue<int>(), duration = spec["duration_ms"]!.GetValue<int>();
        int budget = MotionPolicy.FrameBudget(fps, duration); MotionPolicy.CheckImageBudget(bounds.Width, bounds.Height, 0);
        var frames = new JsonArray(); long totalBytes = 0; Exception? original = null;
        long start = Stopwatch.GetTimestamp(), frequency = Stopwatch.Frequency;
        diagnostics.Write("motion.started", new JsonObject { ["target_fps"] = fps, ["duration_ms"] = duration, ["input_injected"] = false, ["qpc_start"] = start });
        try
        {
            for (int i = 0; i < budget; i++)
            {
                long due = MotionPolicy.DueTicks(i, fps, frequency);
                while (Stopwatch.GetTimestamp() - start < due)
                {
                    double remainingMs = (due - (Stopwatch.GetTimestamp() - start)) * 1000.0 / frequency;
                    if (remainingMs > 2) Thread.Sleep(1); else Thread.SpinWait(64);
                }
                if ((Stopwatch.GetTimestamp() - start) * 1000.0 / frequency > duration + 2000)
                    throw new IOException("motion producer exceeded acquisition deadline; sparse data is not target cadence");
                checkIdentity();
                if (!bounds.Same(remeasure())) throw new IOException("motion capture rectangle changed");
                Desktop.ClearRectangle(host, bounds);
                long begin = Stopwatch.GetTimestamp(); var pixels = Desktop.Pixels(bounds); long end = Stopwatch.GetTimestamp();
                Desktop.ClearRectangle(host, bounds);
                if (!bounds.Same(remeasure())) throw new IOException("motion rectangle changed during frame");
                if (pixels.Length > 16 * 1024 * 1024) throw new IOException("original motion PNG exceeds the per-frame evidence budget");
                totalBytes = checked(totalBytes + pixels.Length); MotionPolicy.CheckImageBudget(bounds.Width, bounds.Height, totalBytes);
                string name = $"motion-{i:D4}.png";
                using (var f = new FileStream(Path.Combine(output, name), FileMode.CreateNew)) f.Write(pixels);
                frames.Add(new JsonObject { ["sample"] = i, ["due_qpc_offset"] = due, ["capture_start_qpc"] = begin,
                    ["capture_end_qpc"] = end, ["frame_path"] = name, ["frame_sha256"] = Canonical.Sha(pixels),
                    ["size_bytes"] = pixels.Length, ["bounds"] = bounds.Json() });
            }
            checkIdentity();
        }
        catch (Exception e) { original = e; }
        var record = new JsonObject { ["schema_version"] = "uios.windows-motion-observation/v0.12",
            ["request_sha256"] = Canonical.Sha(Canonical.Bytes(request)), ["pid"] = pid, ["host_hwnd"] = host.ToInt64(),
            ["qpc_start"] = start, ["qpc_frequency"] = frequency, ["qpc_end"] = Stopwatch.GetTimestamp(),
            ["target_fps"] = fps, ["duration_ms"] = duration, ["frame_budget"] = budget, ["frames"] = frames,
            ["coordinate_space"] = "original native physical capture rectangle; no crop/scale/interpolation",
            ["timing_scope"] = "GDI acquisition interval including encoding, not compositor presentation time",
            ["complete"] = original == null, ["error"] = original == null ? null : ProbeDiagnostics.Error(original),
            ["input_injected"] = false, ["release_authoritative"] = false, ["machine_parity_passed"] = false, ["release_eligible"] = false };
        string path = Path.Combine(output, "motion.json");
        try { Canonical.SaveNew(path, record); }
        catch (Exception saveError)
        {
            if (original == null) throw;
            try { diagnostics.Write("motion.secondary_write_error", ProbeDiagnostics.Error(saveError)); } catch { /* Preserve the original native acquisition error. */ }
        }
        if (original != null) ExceptionDispatchInfo.Capture(original).Throw();
        return new JsonObject { ["path"] = "motion.json", ["sha256"] = Canonical.Sha(File.ReadAllBytes(path)) };
    }
}
