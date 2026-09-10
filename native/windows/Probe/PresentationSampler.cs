using System.Diagnostics;
using System.Runtime.ExceptionServices;
using System.Text.Json.Nodes;

internal static class PresentationSampler
{
    // Clock/source seams exercise the actual bounded state machine in host tests.
    // Production binds them only to Stopwatch and DesktopDuplication.
    internal static JsonObject Capture(JsonObject request, string output, int pid, long host, JsonObject bounds,
        Func<IPresentationSource> open, Action checkTarget, Func<JsonObject> foreground,
        Func<byte[], int, int, byte[]> encode, ProbeDiagnostics diagnostics,
        Func<long>? clock = null, Action<int>? sleep = null, long? clockFrequency = null)
    {
        clock ??= Stopwatch.GetTimestamp; sleep ??= Thread.Sleep;
        long frequency = clockFrequency ?? Stopwatch.Frequency, started = clock();
        var (duration, maxFrames) = PresentationPolicy.Spec(request);
        int width = bounds["width"]!.GetValue<int>(), height = bounds["height"]!.GetValue<int>();
        MotionPolicy.CheckImageBudget(width, height, 0);
        var attempts = new JsonArray(); IPresentationSource? source = null; JsonObject? description = null;
        long? barrier = null, loopEnd = null; long totalBytes = 0, totalMetadata = 0, previousPresent = 0; int frames = 0;
        Exception? original = null;
        diagnostics.Write("presentation.started", new JsonObject { ["duration_ms"] = duration, ["max_frames"] = maxFrames, ["input_injected"] = false });
        try
        {
            checkTarget(); source = open(); description = source.Description.DeepClone().AsObject(); checkTarget();
            barrier = clock(); long deadline = checked(barrier.Value + (long)Math.Ceiling(duration * frequency / 1000.0));
            long previousObservationEnd = barrier.Value;
            while (clock() < deadline)
            {
                if (frames >= maxFrames || attempts.Count >= PresentationPolicy.MaxAttempts) throw new IOException("presentation evidence budget exhausted before full requested window");
                checkTarget(); JsonObject before = foreground(); long attemptStart = clock(); JsonObject? attempt = null;
                try
                {
                    uint timeout = checked((uint)Math.Clamp((long)Math.Ceiling((deadline - clock()) * 1000.0 / frequency), 0, 50));
                    var pixels = source.ReadNext(timeout, deadline);
                    attempt = source.LastAttempt.DeepClone().AsObject(); attempts.Add(attempt);
                    attempt["sequence"] = attempts.Count - 1; attempt["foreground_before"] = before;
                    attempt["frame_path"] = null; attempt["frame_sha256"] = null; attempt["size_bytes"] = null;
                    attempt["image_update_class"] = null; attempt["check_error"] = null;
                    if (pixels != null)
                    {
                        if (pixels.Length != checked(width * height * 4)) throw new IOException("DXGI ROI pixel count differs; no resizing allowed");
                        var png = encode(pixels, width, height);
                        if (png.Length <= 0 || png.Length > 16 * 1024 * 1024) throw new IOException("presentation PNG exceeds per-frame budget");
                        totalBytes = checked(totalBytes + png.Length); MotionPolicy.CheckImageBudget(width, height, totalBytes);
                        string path = $"present-{frames:D4}.png";
                        using (var f = new FileStream(Path.Combine(output, path), FileMode.CreateNew)) f.Write(png);
                        attempt["frame_path"] = path; attempt["frame_sha256"] = Canonical.Sha(png); attempt["size_bytes"] = png.Length;
                        frames++;
                        var info = attempt["frame_info"]!.AsObject();
                        totalMetadata = checked(totalMetadata + info["total_metadata_buffer_size"]!.GetValue<uint>());
                        if (totalMetadata > PresentationPolicy.MaxTotalMetadataBytes) throw new IOException("presentation total metadata budget exceeded");
                        var native = new DxgiInterop.FrameInfo { LastPresentTime = info["last_present_qpc"]!.GetValue<long>(),
                            LastMouseUpdateTime = info["last_mouse_update_qpc"]!.GetValue<long>(), AccumulatedFrames = info["accumulated_frames"]!.GetValue<uint>(),
                            TotalMetadataBufferSize = info["total_metadata_buffer_size"]!.GetValue<uint>(),
                            ProtectedContentMaskedOut = info["protected_content_masked_out"]!.GetValue<bool>() ? 1 : 0 };
                        attempt["image_update_class"] = PresentationPolicy.Freshness(native, barrier.Value, previousPresent, attempt["acquire_end_qpc"]!.GetValue<long>());
                        previousPresent = Math.Max(previousPresent, native.LastPresentTime);
                    }
                    attempt["foreground_after"] = foreground(); checkTarget();
                    attempt["observation_end_qpc"] = clock();
                    PresentationPolicy.CheckAttemptWindow(previousObservationEnd, attempt["acquire_start_qpc"]!.GetValue<long>(), deadline, frequency);
                    previousObservationEnd = attempt["observation_end_qpc"]!.GetValue<long>();
                    if (clock() > deadline + frequency) throw new IOException("presentation producer exceeded completion deadline");
                }
                catch (Exception error)
                {
                    if (attempt == null)
                    {
                        attempt = source.LastAttempt.DeepClone().AsObject(); attempts.Add(attempt);
                        attempt["sequence"] = attempts.Count - 1; attempt["foreground_before"] = before;
                    }
                    attempt["check_error"] = ProbeDiagnostics.Error(error); attempt["observation_end_qpc"] = clock(); throw;
                }
                // Poll at no more than 60 Hz. AccumulatedFrames remains raw: this
                // does NOT assert that every output present was acquired.
                long nextStart = Math.Min(deadline, checked(attemptStart + PresentationPolicy.MinimumStartGap(frequency)));
                while (clock() < nextStart) sleep(Math.Max(1, checked((int)Math.Ceiling((nextStart - clock()) * 1000.0 / frequency))));
            }
            loopEnd = clock();
            PresentationPolicy.CheckWindowTail(previousObservationEnd, loopEnd.Value, deadline, frequency, attempts.Count);
            checkTarget();
        }
        catch (Exception e) { original = e; }
        finally
        {
            try { source?.Dispose(); }
            catch (Exception cleanup)
            {
                if (original == null) original = cleanup;
                else try { diagnostics.Write("presentation.secondary_cleanup_error", ProbeDiagnostics.Error(cleanup)); } catch { }
            }
        }
        var record = new JsonObject
        {
            ["schema_version"] = "uios.windows-presentation-observation/v0.13", ["request_sha256"] = Canonical.Sha(Canonical.Bytes(request)),
            ["pid"] = pid, ["host_hwnd"] = host, ["qpc_request_start"] = started, ["qpc_barrier"] = barrier,
            ["qpc_frequency"] = frequency, ["qpc_loop_end"] = loopEnd, ["qpc_end"] = clock(), ["duration_ms"] = duration, ["max_frames"] = maxFrames,
            ["source"] = description, ["attempts"] = attempts, ["coordinate_space"] = PresentationPolicy.Coordinates, ["timing_scope"] = PresentationPolicy.Timing,
            ["gdi_frame_freshness"] = "unmeasured", ["product_paint_verified"] = false,
            ["capture_stale_vs_app_render_lag"] = "undetermined", ["complete"] = original == null,
            ["error"] = original == null ? null : ProbeDiagnostics.Error(original), ["input_injected"] = false,
            ["release_authoritative"] = false, ["machine_parity_passed"] = false, ["release_eligible"] = false
        };
        string pathOut = Path.Combine(output, "presentation.json");
        try { Canonical.SaveNew(pathOut, record); }
        catch (Exception saveError)
        {
            if (original == null) throw;
            try { diagnostics.Write("presentation.secondary_write_error", ProbeDiagnostics.Error(saveError)); } catch { }
        }
        if (original != null) ExceptionDispatchInfo.Capture(original).Throw();
        return new JsonObject { ["path"] = "presentation.json", ["sha256"] = Canonical.Sha(File.ReadAllBytes(pathOut)) };
    }
}
