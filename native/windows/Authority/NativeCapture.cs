using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json.Nodes;
using System.Windows.Automation;
using System.IO.Compression;

internal static class NativeCapture
{
    [StructLayout(LayoutKind.Sequential)] struct Rect { public int L, T, R, B; public bool Same(Rect v) => L == v.L && T == v.T && R == v.R && B == v.B; }
    [StructLayout(LayoutKind.Sequential)] struct BitmapInfo { public uint Size; public int Width, Height; public ushort Planes, Bits; public uint Compression, SizeImage; public int X, Y; public uint Used, Important; }
    delegate bool EnumProc(nint h, nint p);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc callback, nint data);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(nint h);
    [DllImport("user32.dll")] static extern bool IsIconic(nint h);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(nint h, out uint pid);
    [DllImport("user32.dll")] static extern bool GetWindowRect(nint h, out Rect rect);
    [DllImport("user32.dll")] static extern nint GetForegroundWindow();
    [DllImport("user32.dll")] static extern int GetSystemMetrics(int index);
    [DllImport("user32.dll")] static extern nint GetDC(nint h);
    [DllImport("user32.dll")] static extern int ReleaseDC(nint h, nint dc);
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(nint context);
    [DllImport("user32.dll")] static extern nint OpenInputDesktop(uint flags, bool inherit, uint access);
    [DllImport("user32.dll")] static extern bool CloseDesktop(nint desktop);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern bool GetUserObjectInformationW(nint obj, int index, StringBuilder value, int length, out int needed);
    [DllImport("dwmapi.dll")] static extern int DwmGetWindowAttribute(nint h, int attr, out int value, int size);
    [DllImport("gdi32.dll")] static extern nint CreateCompatibleDC(nint dc);
    [DllImport("gdi32.dll")] static extern nint CreateDIBSection(nint dc, ref BitmapInfo info, uint use, out nint bits, nint section, uint offset);
    [DllImport("gdi32.dll")] static extern nint SelectObject(nint dc, nint item);
    [DllImport("gdi32.dll")] static extern bool BitBlt(nint dst, int x, int y, int w, int h, nint src, int sx, int sy, uint rop);
    [DllImport("gdi32.dll")] static extern bool DeleteObject(nint o);
    [DllImport("gdi32.dll")] static extern bool DeleteDC(nint d);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern bool QueryFullProcessImageName(nint process, uint flags, StringBuilder image, ref int size);
    static JsonObject RectJson(Rect r) => new() { ["x"] = r.L, ["y"] = r.T, ["width"] = r.R - r.L, ["height"] = r.B - r.T };
    static void DefaultDesktop()
    {
        var d = OpenInputDesktop(0, false, 1); if (d == 0) throw new IOException("input desktop unavailable/locked; no capture");
        try { var s = new StringBuilder(256); if (!GetUserObjectInformationW(d, 2, s, 512, out _) || s.ToString() != "Default") throw new IOException("secure/non-default desktop cannot be captured"); } finally { CloseDesktop(d); }
    }
    static Rect Visible(nint window, int pid)
    {
        DefaultDesktop(); GetWindowThreadProcessId(window, out var owner);
        if (owner != pid || !IsWindowVisible(window) || IsIconic(window) || GetForegroundWindow() != window || !GetWindowRect(window, out var rect))
            throw new IOException("capture requires the live product's foreground, visible, non-minimized top-level window");
        if (DwmGetWindowAttribute(window, 14, out int cloaked, 4) != 0 || cloaked != 0) throw new IOException("window is cloaked/unverifiable");
        if (rect.R <= rect.L || rect.B <= rect.T || rect.R - rect.L > 8192 || rect.B - rect.T > 8192) throw new IOException("window rectangle outside bounds");
        int vx = GetSystemMetrics(76), vy = GetSystemMetrics(77);
        if (rect.L < vx || rect.T < vy || rect.R > vx + GetSystemMetrics(78) || rect.B > vy + GetSystemMetrics(79)) throw new IOException("off-screen/clipped window cannot be captured");
        // GDI samples actual desktop pixels, NOT WM_PRINT supplied by the app.
        // Refuse any overlapping window above the target; no automatic crop/mask.
        bool reached = false, occluded = false;
        EnumWindows((h, _) => { if (h == window) { reached = true; return false; } if (IsWindowVisible(h) && !IsIconic(h) && GetWindowRect(h, out var v) && v.L < rect.R && v.R > rect.L && v.T < rect.B && v.B > rect.T) occluded = true; return true; }, 0);
        if (!reached || occluded) throw new IOException("window has overlapping compositor surfaces; no uncontaminated rectangle proof");
        return rect;
    }
    static byte[] Pixels(Rect rect)
    {
        int width = rect.R - rect.L, height = rect.B - rect.T; var dc = GetDC(0); var mem = CreateCompatibleDC(dc);
        var info = new BitmapInfo { Size = (uint)Marshal.SizeOf<BitmapInfo>(), Width = width, Height = -height, Planes = 1, Bits = 32 };
        var bmp = CreateDIBSection(dc, ref info, 0, out var bits, 0, 0); nint previous = 0;
        try
        {
            if (dc == 0 || mem == 0 || bmp == 0 || bits == 0) throw new IOException("native compositor buffer unavailable"); previous = SelectObject(mem, bmp);
            if (!BitBlt(mem, 0, 0, width, height, dc, rect.L, rect.T, 0x40CC0020)) throw new IOException("desktop BitBlt failed");
            var data = new byte[checked(width * height * 4)]; Marshal.Copy(bits, data, 0, data.Length);
            using var pixels = new MemoryStream(); for (int y = 0; y < height; y++) { pixels.WriteByte(0); for (int x = 0; x < width; x++) { int i = (y * width + x) * 4; pixels.WriteByte(data[i + 2]); pixels.WriteByte(data[i + 1]); pixels.WriteByte(data[i]); pixels.WriteByte(255); } }
            using var output = new MemoryStream(); output.Write(new byte[] { 137, 80, 78, 71, 13, 10, 26, 10 });
            var ihdr = new byte[13]; Write32(ihdr, 0, (uint)width); Write32(ihdr, 4, (uint)height); ihdr[8] = 8; ihdr[9] = 6; Chunk(output, "IHDR", ihdr);
            using var compressed = new MemoryStream(); using (var z = new ZLibStream(compressed, CompressionLevel.Fastest, true)) z.Write(pixels.ToArray()); Chunk(output, "IDAT", compressed.ToArray()); Chunk(output, "IEND", Array.Empty<byte>()); return output.ToArray();
        }
        finally { if (previous != 0) SelectObject(mem, previous); if (bmp != 0) DeleteObject(bmp); if (mem != 0) DeleteDC(mem); if (dc != 0) ReleaseDC(0, dc); }
    }
    static void Write32(byte[] b, int i, uint n) { b[i] = (byte)(n >> 24); b[i + 1] = (byte)(n >> 16); b[i + 2] = (byte)(n >> 8); b[i + 3] = (byte)n; }
    static void Chunk(Stream output, string name, byte[] data) { var n = new byte[4]; Write32(n, 0, (uint)data.Length); output.Write(n); var type = Encoding.ASCII.GetBytes(name); output.Write(type); output.Write(data); uint crc = 0xffffffff; foreach (byte v in type.Concat(data)) { crc ^= v; for (int i = 0; i < 8; i++) crc = (crc >> 1) ^ ((crc & 1) != 0 ? 0xedb88320u : 0); } Write32(n, 0, ~crc); output.Write(n); }
    static JsonObject UIA(nint window)
    {
        var nodes = new JsonArray(); var timer = Stopwatch.StartNew(); bool truncated = false;
        void Walk(AutomationElement node, int depth)
        {
            if (nodes.Count >= 1500 || depth > 30 || timer.ElapsedMilliseconds > 8000) { truncated = true; return; }
            var v = node.Current; var bounds = v.BoundingRectangle;
            nodes.Add(new JsonObject
            {
                ["runtime_id"] = string.Join(".", node.GetRuntimeId()),
                ["automation_id"] = v.AutomationId,
                ["name"] = v.Name,
                ["role"] = v.ControlType.ProgrammaticName,
                ["process_id"] = v.ProcessId,
                ["enabled"] = v.IsEnabled,
                ["offscreen"] = v.IsOffscreen,
                ["focusable"] = v.IsKeyboardFocusable,
                ["focused"] = v.HasKeyboardFocus,
                ["bounds_physical_rounded"] = new JsonArray((long)Math.Round(bounds.X), (long)Math.Round(bounds.Y), (long)Math.Round(bounds.Width), (long)Math.Round(bounds.Height)),
                ["patterns"] = new JsonArray(node.GetSupportedPatterns().Select(p => JsonValue.Create(p.ProgrammaticName)).ToArray())
            });
            for (var child = TreeWalker.RawViewWalker.GetFirstChild(node); child != null; child = TreeWalker.RawViewWalker.GetNextSibling(child)) { Walk(child, depth + 1); if (truncated) break; }
        }
        try { Walk(AutomationElement.FromHandle(window), 0); return new() { ["status"] = truncated ? "partial" : "observed", ["nodes"] = nodes, ["audit_pass"] = false }; }
        catch (Exception e) { return new() { ["status"] = "unverified", ["error"] = e.GetType().Name, ["nodes"] = nodes, ["audit_pass"] = false }; }
    }
    internal static void Run(string keyId, string requestPath, string output)
    {
        var key = Program.KeyRecord(keyId, "capture"); var request = Canonical.Load(requestPath);
        Canonical.Keys(request, "schema_version", "run_id", "cell_id", "target", "candidate_sha256", "implementation_plan_sha256", "contract_sha256", "nonce", "build_path", "executable_relative_path", "expected_files", "expected_file_set_sha256");
        if (Canonical.Text(request, "schema_version") != "uios.windows-native-request/v0.9" || Canonical.Text(request, "target") != "windows") throw new InvalidDataException("Windows native request required");
        foreach (string f in new[] { "implementation_plan_sha256", "contract_sha256", "nonce", "expected_file_set_sha256" }) Canonical.Hash(Canonical.Text(request, f));
        if (request["candidate_sha256"] != null) Canonical.Hash(Canonical.Text(request, "candidate_sha256"));
        if (Directory.Exists(output) || File.Exists(output)) throw new IOException("capture output must be new");
        var root = Path.GetFullPath(Canonical.Text(request, "build_path"));
        if ((File.GetAttributes(root) & FileAttributes.ReparsePoint) != 0 || !Directory.Exists(root)) throw new IOException("regular package directory required");
        if (!root.StartsWith(Path.Combine(Program.Home, "builds") + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
            throw new IOException("stage the measured build under the authority's protected builds directory first");
        Program.RequireProtectedDirectory(Path.Combine(Program.Home, "builds")); Program.RequireProtectedDirectory(root);
        var executable = Canonical.Text(request, "executable_relative_path");
        if (Path.IsPathRooted(executable) || executable.Split('/', '\\').Any(p => p == "..")) throw new IOException("relative executable required");
        var exe = Path.GetFullPath(Path.Combine(root, executable)); if (!exe.StartsWith(root + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase)) throw new IOException("executable escapes package");
        var files = new List<FileStream>(); Process? process = null; bool success = false;
        try
        {
            var entries = new JsonArray();
            foreach (string path in Directory.EnumerateFileSystemEntries(root, "*", SearchOption.AllDirectories).OrderBy(x => Path.GetRelativePath(root, x).Replace('\\', '/'), StringComparer.Ordinal))
            {
                var attr = File.GetAttributes(path); if ((attr & FileAttributes.ReparsePoint) != 0) throw new IOException("package contains reparse point"); if ((attr & FileAttributes.Directory) != 0) { Program.RequireProtectedDirectory(path); continue; }
                if (files.Count >= 100000) throw new IOException("package too large"); var f = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read); files.Add(f);
                entries.Add(new JsonObject { ["path"] = Path.GetRelativePath(root, path).Replace('\\', '/'), ["sha256"] = Convert.ToHexString(SHA256.HashData(f)).ToLowerInvariant(), ["size_bytes"] = f.Length });
            }
            if (entries.Count == 0 || !JsonNode.DeepEquals(entries, request["expected_files"]) || Canonical.Sha(Canonical.Bytes(entries)) != Canonical.Text(request, "expected_file_set_sha256")) throw new IOException("actual immutable file set differs from requested build");
            Program.Confirm("Launch the measured package in THIS guest OS and capture one window. Close other instances first; tray/Explorer-owned surfaces are NOT supported. All files stay read-locked through capture. Not a full UIOS release adapter.", request);
            SetProcessDpiAwarenessContext(new nint(-4));
            process = StandardLaunch.Launch(exe, root); var start = process.StartTime.ToUniversalTime().Ticks;
            Console.WriteLine("Navigate only the declared cell. Bring its top-level window to foreground, then press Enter here and return focus to it within 3 seconds. The broker never clicks/navigates the app."); Console.ReadLine(); Thread.Sleep(3000);
            if (process.HasExited) throw new IOException("measured process exited; attach/forwarded-instance evidence not accepted");
            var pathBuf = new StringBuilder(32768); int length = pathBuf.Capacity;
            if (!QueryFullProcessImageName(process.Handle, 0, pathBuf, ref length) || !string.Equals(Path.GetFullPath(pathBuf.ToString()), exe, StringComparison.OrdinalIgnoreCase)) throw new IOException("OS process image does not match measured package");
            var window = GetForegroundWindow(); var before = Visible(window, process.Id); var png = Pixels(before);
            // UIA providers may block. Run in separate thread and bound the wait;
            // incomplete UIA stays unverified rather than being synthesized.
            var task = Task.Run(() => UIA(window)); var ax = task.Wait(TimeSpan.FromSeconds(10)) ? task.Result : new JsonObject { ["status"] = "timeout", ["audit_pass"] = false };
            if (process.HasExited || process.StartTime.ToUniversalTime().Ticks != start || !before.Same(Visible(window, process.Id))) throw new IOException("window/process changed during capture");
            Directory.CreateDirectory(output); var frame = Path.Combine(output, "frame.png"); using (var f = new FileStream(frame, FileMode.CreateNew)) f.Write(png); Canonical.SaveNew(Path.Combine(output, "uia.json"), ax);
            var observation = new JsonObject
            {
                ["schema_version"] = "uios.windows-native-observation/v0.9",
                ["request"] = request.DeepClone(),
                ["request_sha256"] = Canonical.Sha(Canonical.Bytes(request)),
                ["captured_at"] = DateTimeOffset.UtcNow.ToString("yyyy-MM-dd'T'HH:mm:ss'Z'"),
                ["os"] = Environment.OSVersion.VersionString,
                ["architecture"] = RuntimeInformation.ProcessArchitecture.ToString(),
                ["pid"] = process.Id,
                ["start_time_utc_ticks"] = start,
                ["window_id"] = window.ToInt64(),
                ["bounds"] = RectJson(before),
                ["executable_path"] = exe,
                ["measured_file_set_sha256"] = Canonical.Sha(Canonical.Bytes(entries)),
                ["screen_acquisition"] = "guest-native GDI desktop pixels; unobscured foreground rectangle; not WM_PRINT",
                ["screenshot_sha256"] = Canonical.Sha(png),
                ["uia_sha256"] = Canonical.Sha(File.ReadAllBytes(Path.Combine(output, "uia.json"))),
                ["uia_status"] = ax["status"]!.DeepClone(),
                ["provenance_scope"] = "broker-launched exact read-locked file set; candidate/contract/cell are request bindings, NOT independently established UI state",
                ["release_authoritative"] = false,
                ["machine_parity_passed"] = false,
                ["release_eligible"] = false,
                ["unverified_lanes"] = new JsonArray("visual-parity", "geometry-parity", "semantic-mapping", "tokens", "content", "assets", "interaction", "motion", "accessibility-audit", "focus", "environment-fonts", "compiled-symbol-index", "shell-tray-owner")
            };
            Program.Sign(observation, "native-capture", key); Canonical.SaveNew(Path.Combine(output, "capture.json"), observation); success = true;
            Console.WriteLine("Signed native observation: " + Path.Combine(output, "capture.json") + ". All formal release flags remain false.");
        }
        finally { foreach (var f in files) f.Dispose(); if (process != null) Console.WriteLine($"Broker-launched PID {process.Id} {(success ? "remains open; close it through the app normally" : "may remain open after failure; inspect and close normally")}. No unrelated process stopped."); process?.Dispose(); }
    }
}
