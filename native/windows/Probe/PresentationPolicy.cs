using System.Text.Json.Nodes;

internal static class PresentationPolicy
{
    internal const int MaxFrames = 301, MaxAttempts = 512, MaxMetadataBytes = 32768, MaxObservationGapMs = 100;
    internal const long MaxTotalMetadataBytes = 256 * 1024;
    internal const string Coordinates = "unscaled physical ROI from the uniquely containing output; native CopySubresourceRegion, no design-fit crop";
    internal const string Timing = "DXGI output LastPresentTime QPC; not product paint, scanout or action completion";
    internal static (int Duration, int Frames) Spec(JsonObject request)
    {
        var spec = request["presentation_capture"]!.AsObject(); Canonical.Keys(spec, "duration_ms", "max_frames");
        int duration = spec["duration_ms"]!.GetValue<int>(), frames = spec["max_frames"]!.GetValue<int>();
        if (duration < 1000 || duration > 5000 || frames < 1 || frames > MaxFrames || request["samples"]!.GetValue<int>() != 1)
            throw new IOException("presentation capture requires one semantic snapshot, 1000-5000 ms and 1-301 frames");
        return (duration, frames);
    }
    internal static bool Contains(DxgiInterop.Rect outer, DxgiInterop.Rect inner) =>
        inner.L < inner.R && inner.T < inner.B && outer.L <= inner.L && outer.T <= inner.T && outer.R >= inner.R && outer.B >= inner.B;
    internal static void CheckOutput(DxgiInterop.OutputDesc output, DxgiInterop.DuplicationDesc duplication, DxgiInterop.Rect target)
    {
        if (IntPtr.Size != 8 || output.AttachedToDesktop == 0 || output.Monitor == 0 || !Contains(output.DesktopCoordinates, target))
            throw new IOException("presentation requires a 64-bit observer and one attached containing output");
        if (output.Rotation != 1 || duplication.Rotation != 1) throw new IOException("rotated/unspecified output is not qualified; no rotation fallback");
        if (duplication.ModeDesc.Format != 87 || duplication.ModeDesc.Width != (long)output.DesktopCoordinates.R - output.DesktopCoordinates.L ||
            duplication.ModeDesc.Height != (long)output.DesktopCoordinates.B - output.DesktopCoordinates.T)
            throw new IOException("desktop duplication format/physical dimensions changed");
    }
    internal static string Freshness(DxgiInterop.FrameInfo info, long barrier, long previousPresent, long acquired)
    {
        if (barrier <= 0 || acquired < barrier || info.LastPresentTime < 0 || info.LastPresentTime > acquired ||
            info.LastMouseUpdateTime < 0 || info.LastMouseUpdateTime > acquired) throw new IOException("invalid DXGI QPC timing");
        if (info.ProtectedContentMaskedOut != 0) throw new IOException("DXGI reports protected-content masking; original raster is not available");
        if (info.LastPresentTime == 0)
        {
            if (info.AccumulatedFrames != 0 || info.TotalMetadataBufferSize != 0) throw new IOException("inconsistent no-image-update metadata");
            return "no_desktop_image_update";
        }
        if (info.AccumulatedFrames == 0) throw new IOException("nonzero present has no accumulated desktop update");
        if (info.LastPresentTime <= barrier) return "pre_barrier_desktop_image";
        return info.LastPresentTime > previousPresent ? "post_barrier_output_update" : "nonadvancing_output_timestamp";
    }
    internal static long MinimumStartGap(long frequency)
    {
        if (frequency <= 0) throw new IOException("invalid presentation clock frequency");
        return checked((frequency + 59) / 60); // 16 ms would be 62.5 Hz and exhaust 301 frames in <5s.
    }
    internal static void CheckAttemptWindow(long previousEnd, long begin, long deadline, long frequency)
    {
        if (frequency <= 0 || begin < previousEnd || begin >= deadline || (begin - previousEnd) * 1000.0 / frequency > MaxObservationGapMs)
            throw new IOException("presentation attempt outside active window or observation gap budget");
    }
    internal static void CheckWindowTail(long lastEnd, long loopEnd, long deadline, long frequency, int attempts)
    {
        if (frequency <= 0 || attempts < 1 || loopEnd < deadline || loopEnd < lastEnd || (loopEnd - lastEnd) * 1000.0 / frequency > MaxObservationGapMs)
            throw new IOException("presentation terminal boundary does not cover full observation window");
    }
    internal static JsonObject Rectangle(DxgiInterop.Rect r) => new() { ["x"] = r.L, ["y"] = r.T, ["width"] = checked(r.R - r.L), ["height"] = checked(r.B - r.T) };
    internal static JsonObject Frame(DxgiInterop.FrameInfo f) => new()
    {
        ["last_present_qpc"] = f.LastPresentTime, ["last_mouse_update_qpc"] = f.LastMouseUpdateTime,
        ["accumulated_frames"] = f.AccumulatedFrames, ["rects_coalesced"] = f.RectsCoalesced != 0,
        ["protected_content_masked_out"] = f.ProtectedContentMaskedOut != 0,
        ["pointer_position"] = new JsonObject { ["x"] = f.PointerPosition.Position.X, ["y"] = f.PointerPosition.Position.Y, ["visible"] = f.PointerPosition.Visible != 0 },
        ["total_metadata_buffer_size"] = f.TotalMetadataBufferSize, ["pointer_shape_buffer_size"] = f.PointerShapeBufferSize
    };
}
