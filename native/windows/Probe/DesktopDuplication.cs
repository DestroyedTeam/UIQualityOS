using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json.Nodes;
using static DxgiInterop;

internal interface IPresentationSource : IDisposable
{
    JsonObject Description { get; }
    JsonObject LastAttempt { get; }
    byte[]? ReadNext(uint timeoutMs, long deadlineQpc);
}

// A separate acquisition backend. Failure NEVER falls back to GDI and never
// retries by opening a new duplication epoch within the same evidence record.
internal sealed class DesktopDuplication : IPresentationSource
{
    nint factory, adapter, output, device, context, duplication, staging;
    readonly Rect target;
    OutputDesc outputDescription;
    DuplicationDesc duplicationDescription;
    public JsonObject Description { get; private set; } = new();
    public JsonObject LastAttempt { get; private set; } = new();

    internal DesktopDuplication(Rect target)
    {
        this.target = target;
        if (!OperatingSystem.IsWindows() || IntPtr.Size != 8) throw new IOException("native 64-bit Windows duplication required");
        MotionPolicy.CheckImageBudget(checked(target.R - target.L), checked(target.B - target.T), 0);
        try
        {
            Check(CreateDXGIFactory1(in Factory1, out factory), "CreateDXGIFactory1");
            int matches = 0; bool adapterEnd = false;
            for (uint a = 0; a < 32; a++)
            {
                int hr = Method<Enumerate>(factory, 12)(factory, a, out var candidateAdapter);
                if (hr == NotFound) { Release(ref candidateAdapter); adapterEnd = true; break; }
                try
                {
                    Check(hr, "EnumAdapters1"); bool outputEnd = false;
                    for (uint o = 0; o < 32; o++)
                    {
                        hr = Method<Enumerate>(candidateAdapter, 7)(candidateAdapter, o, out var candidateOutput);
                        if (hr == NotFound) { Release(ref candidateOutput); outputEnd = true; break; }
                        try
                        {
                            Check(hr, "EnumOutputs"); Check(Method<GetOutputDesc>(candidateOutput, 7)(candidateOutput, out var desc), "IDXGIOutput.GetDesc");
                            if (desc.AttachedToDesktop != 0 && PresentationPolicy.Contains(desc.DesktopCoordinates, target))
                            {
                                matches++;
                                if (matches > 1) throw new IOException("ambiguous containing outputs; mirrored captures are not silently selected");
                                Method<Ref>(candidateAdapter, 1)(candidateAdapter); adapter = candidateAdapter;
                                Method<Ref>(candidateOutput, 1)(candidateOutput); output = candidateOutput;
                                outputDescription = desc;
                            }
                        }
                        finally { Release(ref candidateOutput); }
                    }
                    if (!outputEnd) throw new IOException("output enumeration exceeded its complete-search budget");
                }
                finally { Release(ref candidateAdapter); }
            }
            if (!adapterEnd || matches != 1) throw new IOException("one uniquely containing output required; cross-monitor capture is not supported");
            Check(Method<GetAdapterDesc>(adapter, 10)(adapter, out var adapterDesc), "IDXGIAdapter1.GetDesc1");
            // UNKNOWN driver type with the exact enumerated adapter; no WARP or default-adapter substitution.
            Check(D3D11CreateDevice(adapter, 0, 0, 0x20, 0, 0, 7, out device, out var feature, out context), "D3D11CreateDevice");
            nint out1 = QI(output, Output1);
            try { Check(Method<Duplicate>(out1, 22)(out1, device, out duplication), "DuplicateOutput"); }
            finally { Release(ref out1); }
            Method<GetDuplicationDesc>(duplication, 7)(duplication, out duplicationDescription);
            PresentationPolicy.CheckOutput(outputDescription, duplicationDescription, target);
            var texture = new TextureDesc { Width = checked((uint)(target.R - target.L)), Height = checked((uint)(target.B - target.T)),
                MipLevels = 1, ArraySize = 1, Format = 87, SampleCount = 1, Usage = 3, CPUAccessFlags = 0x20000 };
            Check(Method<CreateTexture>(device, 5)(device, in texture, 0, out staging), "CreateTexture2D staging ROI");
            Description = new JsonObject
            {
                ["backend"] = "dxgi-desktop-duplication", ["device_name"] = outputDescription.DeviceName,
                ["monitor_handle"] = outputDescription.Monitor.ToInt64(), ["attached_to_desktop"] = true,
                ["desktop_bounds"] = PresentationPolicy.Rectangle(outputDescription.DesktopCoordinates),
                ["capture_bounds"] = PresentationPolicy.Rectangle(target), ["rotation"] = duplicationDescription.Rotation,
                ["format"] = duplicationDescription.ModeDesc.Format, ["texture_width"] = duplicationDescription.ModeDesc.Width,
                ["texture_height"] = duplicationDescription.ModeDesc.Height, ["desktop_image_in_system_memory"] = duplicationDescription.DesktopImageInSystemMemory != 0,
                ["refresh_rate_numerator"] = duplicationDescription.ModeDesc.RefreshRate.Numerator, ["refresh_rate_denominator"] = duplicationDescription.ModeDesc.RefreshRate.Denominator,
                ["adapter_description"] = adapterDesc.Description, ["adapter_vendor_id"] = adapterDesc.VendorId,
                ["adapter_device_id"] = adapterDesc.DeviceId, ["adapter_luid"] = unchecked((uint)adapterDesc.LuidHigh).ToString("x8") + adapterDesc.LuidLow.ToString("x8"),
                ["feature_level"] = feature, ["unique_containing_output_count"] = matches,
                ["pixel_encoding"] = "native BGR channels, unused alpha omitted in RGB PNG; no cursor overlay",
                ["metadata_coordinates"] = "unrotated output-local physical pixels"
            };
        }
        catch { Dispose(); throw; }
    }

    void CheckOutputIdentity()
    {
        // SDK IDXGIFactory1.IsCurrent is BOOL at slot 13. A topology change starts
        // a NEW job, rather than quietly selecting a different output mid-run.
        if (Method<BooleanCall>(factory, 13)(factory) == 0) throw new IOException("DXGI topology changed; new capture epoch required");
        Check(Method<GetOutputDesc>(output, 7)(output, out var now), "recheck output identity");
        PresentationPolicy.CheckOutput(now, duplicationDescription, target);
        if (now.DeviceName != outputDescription.DeviceName || now.Monitor != outputDescription.Monitor ||
            !JsonNode.DeepEquals(PresentationPolicy.Rectangle(now.DesktopCoordinates), PresentationPolicy.Rectangle(outputDescription.DesktopCoordinates)))
            throw new IOException("DXGI output identity changed");
    }

    JsonArray Rectangles(uint capacity, bool moves)
    {
        var result = new JsonArray(); if (capacity == 0) return result;
        if (capacity > PresentationPolicy.MaxMetadataBytes) throw new IOException("DXGI per-frame metadata budget exceeded");
        nint buffer = Marshal.AllocHGlobal(checked((int)capacity));
        try
        {
            Check(Method<GetRects>(duplication, moves ? 10 : 9)(duplication, capacity, buffer, out uint required), moves ? "GetFrameMoveRects" : "GetFrameDirtyRects");
            int size = moves ? Marshal.SizeOf<MoveRect>() : Marshal.SizeOf<Rect>();
            if (required > capacity || required % size != 0) throw new IOException("invalid native rectangle buffer size");
            var surface = new Rect { R = checked((int)duplicationDescription.ModeDesc.Width), B = checked((int)duplicationDescription.ModeDesc.Height) };
            for (int i = 0; i < required / size; i++)
            {
                nint p = buffer + i * size;
                if (moves)
                {
                    var value = Marshal.PtrToStructure<MoveRect>(p); var dest = value.DestinationRect;
                    var source = new Rect { L = value.SourcePoint.X, T = value.SourcePoint.Y,
                        R = checked(value.SourcePoint.X + dest.R - dest.L), B = checked(value.SourcePoint.Y + dest.B - dest.T) };
                    if (!PresentationPolicy.Contains(surface, dest) || !PresentationPolicy.Contains(surface, source)) throw new IOException("move rectangle outside native output");
                    result.Add(new JsonObject { ["source_x"] = value.SourcePoint.X, ["source_y"] = value.SourcePoint.Y, ["destination"] = PresentationPolicy.Rectangle(dest) });
                }
                else
                {
                    var value = Marshal.PtrToStructure<Rect>(p);
                    if (!PresentationPolicy.Contains(surface, value)) throw new IOException("dirty rectangle outside native output");
                    result.Add(PresentationPolicy.Rectangle(value));
                }
            }
            return result;
        }
        finally { Marshal.FreeHGlobal(buffer); }
    }

    public byte[]? ReadNext(uint timeoutMs, long deadlineQpc)
    {
        LastAttempt = new JsonObject { ["kind"] = "incomplete", ["acquire_start_qpc"] = null,
            ["acquire_end_qpc"] = null, ["acquire_hresult"] = null, ["frame_info"] = null, ["dirty_rects"] = null, ["move_rects"] = null,
            ["copy_end_qpc"] = null, ["release_frame_hresult"] = null, ["row_pitch"] = null, ["map_attempts"] = 0 };
        if (timeoutMs > 50 || deadlineQpc <= Stopwatch.GetTimestamp()) throw new IOException("finite DXGI acquisition deadline required");
        CheckOutputIdentity(); nint resource = 0, texture = 0; bool acquired = false; Exception? primary = null;
        try
        {
            long begin = Stopwatch.GetTimestamp(); LastAttempt["acquire_start_qpc"] = begin;
            if (begin >= deadlineQpc) throw new IOException("output identity check exceeded acquisition window");
            timeoutMs = Math.Min(timeoutMs, checked((uint)Math.Ceiling((deadlineQpc - begin) * 1000.0 / Stopwatch.Frequency)));
            int hr = Method<Acquire>(duplication, 8)(duplication, timeoutMs, out var info, out resource);
            LastAttempt["acquire_end_qpc"] = Stopwatch.GetTimestamp(); LastAttempt["acquire_hresult"] = hr;
            if (hr == WaitTimeout) { LastAttempt["kind"] = "timeout"; return null; }
            Check(hr, "AcquireNextFrame"); acquired = true; LastAttempt["kind"] = "frame";
            LastAttempt["frame_info"] = PresentationPolicy.Frame(info);
            if (info.ProtectedContentMaskedOut != 0) throw new IOException("DXGI reports protected-content masking; pixels are not original");
            LastAttempt["dirty_rects"] = Rectangles(info.TotalMetadataBufferSize, false);
            LastAttempt["move_rects"] = Rectangles(info.TotalMetadataBufferSize, true);
            if (LastAttempt["dirty_rects"]!.AsArray().Count * 16L + LastAttempt["move_rects"]!.AsArray().Count * 24L > info.TotalMetadataBufferSize)
                throw new IOException("native rectangle metadata exceeds reported total size");
            texture = QI(resource, Texture2D); Method<GetTextureDesc>(texture, 10)(texture, out var desc);
            if (desc.Width != duplicationDescription.ModeDesc.Width || desc.Height != duplicationDescription.ModeDesc.Height ||
                desc.Format != 87 || desc.MipLevels != 1 || desc.ArraySize != 1 || desc.SampleCount != 1 || desc.SampleQuality != 0)
                throw new IOException("acquired texture format/size/sample layout differs from bound output");
            var box = new Box { Left = checked((uint)(target.L - outputDescription.DesktopCoordinates.L)),
                Top = checked((uint)(target.T - outputDescription.DesktopCoordinates.T)),
                Right = checked((uint)(target.R - outputDescription.DesktopCoordinates.L)),
                Bottom = checked((uint)(target.B - outputDescription.DesktopCoordinates.T)), Back = 1 };
            Method<CopyRegion>(context, 46)(context, staging, 0, 0, 0, 0, texture, 0, in box);
            Method<Flush>(context, 111)(context); // Submit the observer's GPU copy, not a product/window repaint.
            long mapDeadline = Math.Min(checked(deadlineQpc + Stopwatch.Frequency / 2), Stopwatch.GetTimestamp() + Stopwatch.Frequency / 4);
            Mapped mapped; int attempts = 0;
            do
            {
                attempts++; hr = Method<Map>(context, 14)(context, staging, 0, 1, 0x100000, out mapped);
                LastAttempt["map_attempts"] = attempts;
                if (hr != StillDrawing) break;
                if (Stopwatch.GetTimestamp() >= mapDeadline) throw new IOException("GPU readback deadline exceeded; no old frame reuse");
                Thread.Sleep(1);
            } while (true);
            Check(hr, "Map staging ROI");
            try
            {
                int width = checked(target.R - target.L), height = checked(target.B - target.T), stride = checked(width * 4);
                if (mapped.Data == 0 || mapped.RowPitch < stride || mapped.RowPitch > 128 * 1024 * 1024 || (long)mapped.RowPitch * height > 256 * 1024 * 1024)
                    throw new IOException("invalid/budget-exceeding native row pitch");
                LastAttempt["row_pitch"] = mapped.RowPitch;
                byte[] pixels = new byte[checked(stride * height)];
                for (int row = 0; row < height; row++) Marshal.Copy(mapped.Data + checked((int)(row * (long)mapped.RowPitch)), pixels, row * stride, stride);
                LastAttempt["copy_end_qpc"] = Stopwatch.GetTimestamp(); CheckOutputIdentity(); return pixels;
            }
            finally { Method<Unmap>(context, 15)(context, staging, 0); }
        }
        catch (Exception error) { primary = error; throw; }
        finally
        {
            Release(ref texture); Release(ref resource);
            if (acquired)
            {
                int hr = Method<ReleaseFrame>(duplication, 14)(duplication); LastAttempt["release_frame_hresult"] = hr;
                if (primary == null) Check(hr, "ReleaseFrame");
            }
        }
    }

    public void Dispose()
    {
        Release(ref staging); Release(ref duplication); Release(ref context); Release(ref device);
        Release(ref output); Release(ref adapter); Release(ref factory);
    }
}
