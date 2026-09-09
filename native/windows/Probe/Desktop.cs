using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json.Nodes;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Microsoft.Win32;

internal static class Desktop
{
    [StructLayout(LayoutKind.Sequential)] internal struct Rect
    {
        public int L, T, R, B;
        internal int Width => R - L; internal int Height => B - T;
        internal JsonObject Json() => new() { ["x"] = L, ["y"] = T, ["width"] = Width, ["height"] = Height };
        internal bool Contains(Rect b) => b.L >= L && b.T >= T && b.R <= R && b.B <= B;
        internal bool Same(Rect b) => L == b.L && T == b.T && R == b.R && B == b.B;
    }
    [StructLayout(LayoutKind.Sequential)] struct BitmapInfo { public uint Size; public int Width, Height; public ushort Planes, Bits; public uint Compression, SizeImage; public int X, Y; public uint Used, Important; }
    [StructLayout(LayoutKind.Sequential)] struct HighContrast { public uint size, flags; public nint scheme; }
    [StructLayout(LayoutKind.Sequential)] struct GuiInfo { public uint size, flags; public nint active, focus, capture, menuOwner, moveSize, caret; public Rect caretRect; }
    [StructLayout(LayoutKind.Sequential)] struct IconIdentifier { public uint size; public nint owner; public uint uid; public Guid guid; }
    internal delegate bool EnumProc(nint h, nint p);
    [DllImport("user32.dll")] internal static extern bool EnumWindows(EnumProc cb, nint data);
    [DllImport("user32.dll")] internal static extern uint GetWindowThreadProcessId(nint h, out uint pid);
    [DllImport("user32.dll")] internal static extern nint GetForegroundWindow();
    [DllImport("user32.dll")] internal static extern nint GetShellWindow();
    [DllImport("user32.dll")] internal static extern nint GetAncestor(nint h, uint flags);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern nint FindWindowExW(nint parent, nint after, string? cls, string? title);
    [DllImport("user32.dll")] internal static extern bool GetWindowRect(nint h, out Rect r);
    [DllImport("user32.dll")] internal static extern bool IsWindowVisible(nint h);
    [DllImport("user32.dll")] internal static extern bool IsIconic(nint h);
    [DllImport("user32.dll")] static extern bool GetGUIThreadInfo(uint id, ref GuiInfo info);
    [DllImport("user32.dll")] static extern uint GetDpiForWindow(nint h);
    [DllImport("user32.dll")] static extern int GetSystemMetrics(int n);
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(nint context);
    [DllImport("user32.dll")] static extern nint OpenInputDesktop(uint flags, bool inherit, uint access);
    [DllImport("user32.dll")] static extern bool CloseDesktop(nint desktop);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern bool GetUserObjectInformationW(nint h, int n, StringBuilder value, int bytes, out int needed);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern bool SystemParametersInfoW(uint n, uint x, ref HighContrast value, uint flags);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, EntryPoint = "SystemParametersInfoW")] static extern bool BoolParameter(uint n, uint x, out int value, uint flags);
    [DllImport("user32.dll")] static extern nint GetDC(nint h);
    [DllImport("user32.dll")] static extern int ReleaseDC(nint h, nint dc);
    [DllImport("gdi32.dll")] static extern nint CreateCompatibleDC(nint dc);
    [DllImport("gdi32.dll")] static extern nint CreateDIBSection(nint dc, ref BitmapInfo b, uint usage, out nint bits, nint section, uint offset);
    [DllImport("gdi32.dll")] static extern nint SelectObject(nint dc, nint value);
    [DllImport("gdi32.dll")] static extern bool BitBlt(nint d, int x, int y, int w, int h, nint s, int sx, int sy, uint flags);
    [DllImport("gdi32.dll")] static extern bool DeleteObject(nint h);
    [DllImport("gdi32.dll")] static extern bool DeleteDC(nint h);
    [DllImport("dwmapi.dll")] static extern int DwmGetWindowAttribute(nint h, int attr, out int value, int bytes);
    [DllImport("shell32.dll")] static extern int Shell_NotifyIconGetRect(ref IconIdentifier icon, out Rect rect);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern int GetUserDefaultLocaleName(StringBuilder s, int size);
    [DllImport("kernel32.dll")] static extern bool IsWow64Process2(nint p, out ushort process, out ushort native);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern bool QueryFullProcessImageNameW(nint p, uint flags, StringBuilder s, ref int size);

    internal static void Initialize() { if (!SetProcessDpiAwarenessContext(new nint(-4))) throw new IOException("cannot establish per-monitor physical coordinate mode"); }
    internal static void CheckDesktop()
    {
        var d = OpenInputDesktop(0, false, 1); if (d == 0) throw new IOException("locked/inaccessible input desktop");
        try { var s = new StringBuilder(256); if (!GetUserObjectInformationW(d, 2, s, 512, out _) || s.ToString() != "Default") throw new IOException("secure/non-default input desktop"); } finally { CloseDesktop(d); }
    }
    internal static JsonObject ProcessIdentity(Process p)
    {
        if (p.HasExited || p.SessionId != Process.GetCurrentProcess().SessionId) throw new IOException("dead process or different interactive session");
        var text = new StringBuilder(32768); int size = text.Capacity;
        if (!QueryFullProcessImageNameW(p.Handle, 0, text, ref size)) throw new IOException("cannot measure live process executable");
        if (!IsWow64Process2(p.Handle, out var emulated, out var native)) throw new IOException("cannot measure native/process architecture");
        return new() { ["pid"] = p.Id, ["session_id"] = p.SessionId, ["start_time_utc_ticks"] = p.StartTime.ToUniversalTime().Ticks, ["executable_path"] = Path.GetFullPath(text.ToString()), ["process_machine"] = emulated, ["native_machine"] = native, ["os_architecture"] = RuntimeInformation.OSArchitecture.ToString(), ["observer_architecture"] = RuntimeInformation.ProcessArchitecture.ToString() };
    }
    internal static Rect Window(nint hwnd, int pid)
    {
        GetWindowThreadProcessId(hwnd, out var owner);
        if (owner != pid || !GetWindowRect(hwnd, out var r) || !IsWindowVisible(hwnd) || IsIconic(hwnd)) throw new IOException("wrong-owner/nonvisible window");
        ClearRectangle(hwnd, r); return r;
    }
    internal static Rect Tray(nint owner, uint uid, Guid guid, int productPid)
    {
        // For nonzero GUID, Shell ignores owner/uid. A supplied product HWND
        // therefore cannot establish ownership of that GUID's icon.
        if (guid != Guid.Empty) throw new IOException("GUID-only tray ownership needs a separately qualified registration producer; this probe supports owner HWND + uid only");
        GetWindowThreadProcessId(owner, out var actual);
        if (owner == 0 || actual != productPid) throw new IOException("tray registration owner HWND must belong to the measured product PID");
        var id = new IconIdentifier { size = (uint)Marshal.SizeOf<IconIdentifier>(), owner = owner, uid = uid, guid = guid };
        if (Shell_NotifyIconGetRect(ref id, out var r) != 0) throw new IOException("OS did not resolve this product-owned notification identifier");
        return r;
    }
    internal static List<(nint Owner, uint Id, Rect Bounds)> DiscoverTray(int pid)
    {
        // Read-only bounded discovery of notification IDs. Unknown GUID-only or
        // out-of-range registrations remain unresolved, never guessed.
        var windows = new HashSet<nint>();
        EnumWindows((h, _) => { GetWindowThreadProcessId(h, out var owner); if (owner == pid) windows.Add(h); return windows.Count <= 16; }, 0);
        nint cursor = 0;
        for (int n = 0; n < 512 && windows.Count <= 16; n++)
        {
            cursor = FindWindowExW(new nint(-3), cursor, null, null); if (cursor == 0) break;
            GetWindowThreadProcessId(cursor, out var owner); if (owner == pid) windows.Add(cursor);
        }
        if (windows.Count > 16) throw new IOException("tray owner discovery exceeds 16-window budget; provide the actual identifier");
        var found = new List<(nint, uint, Rect)>();
        foreach (var h in windows) for (uint id = 0; id < 32; id++)
        {
            var key = new IconIdentifier { size = (uint)Marshal.SizeOf<IconIdentifier>(), owner = h, uid = id };
            if (Shell_NotifyIconGetRect(ref key, out var r) == 0 && r.Width > 0 && r.Height > 0) found.Add((h, id, r));
        }
        return found;
    }
    internal static void ClearRectangle(nint host, Rect r)
    {
        CheckDesktop();
        if (r.Width < 1 || r.Height < 1 || r.Width > 8192 || r.Height > 8192 || (long)r.Width * r.Height > 16000000) throw new IOException("invalid/over-budget capture rectangle");
        int x = GetSystemMetrics(76), y = GetSystemMetrics(77);
        if (r.L < x || r.T < y || r.R > x + GetSystemMetrics(78) || r.B > y + GetSystemMetrics(79)) throw new IOException("offscreen/clipped capture");
        if (!IsWindowVisible(host) || IsIconic(host) || DwmGetWindowAttribute(host, 14, out int cloaked, 4) != 0 || cloaked != 0) throw new IOException("capture host is not visible");
        bool reached = false, occluded = false;
        EnumWindows((h, _) => { if (h == host) { reached = true; return false; } if (IsWindowVisible(h) && !IsIconic(h) && GetWindowRect(h, out var b) && b.L < r.R && b.R > r.L && b.T < r.B && b.B > r.T) occluded = true; return true; }, 0);
        if (!reached || occluded) throw new IOException("overlapping window prevents uncontaminated desktop pixels");
    }
    internal static byte[] Pixels(Rect r)
    {
        var dc = GetDC(0); var mem = CreateCompatibleDC(dc); var info = new BitmapInfo { Size = (uint)Marshal.SizeOf<BitmapInfo>(), Width = r.Width, Height = -r.Height, Planes = 1, Bits = 32 };
        var bmp = CreateDIBSection(dc, ref info, 0, out var bits, 0, 0); nint previous = 0;
        try
        {
            if (dc == 0 || mem == 0 || bmp == 0 || bits == 0) throw new IOException("GDI allocation failed"); previous = SelectObject(mem, bmp);
            if (!BitBlt(mem, 0, 0, r.Width, r.Height, dc, r.L, r.T, 0x40CC0020)) throw new IOException("GDI desktop read failed");
            var pixels = new byte[checked(r.Width * r.Height * 4)]; Marshal.Copy(bits, pixels, 0, pixels.Length);
            for (int i = 3; i < pixels.Length; i += 4) pixels[i] = 255;
            var image = BitmapSource.Create(r.Width, r.Height, 96, 96, PixelFormats.Bgra32, null, pixels, r.Width * 4);
            var encoder = new PngBitmapEncoder(); encoder.Frames.Add(BitmapFrame.Create(image)); using var stream = new MemoryStream(); encoder.Save(stream); return stream.ToArray();
        }
        finally { if (previous != 0) SelectObject(mem, previous); if (bmp != 0) DeleteObject(bmp); if (mem != 0) DeleteDC(mem); if (dc != 0) ReleaseDC(0, dc); }
    }
    internal static JsonObject EnvironmentFacts(nint hwnd)
    {
        var high = new HighContrast { size = (uint)Marshal.SizeOf<HighContrast>() };
        bool highKnown = SystemParametersInfoW(0x0042, high.size, ref high, 0);
        bool motionKnown = BoolParameter(0x1042, 0, out int animation, 0);
        var locale = new StringBuilder(85); var localeKnown = GetUserDefaultLocaleName(locale, locale.Capacity) != 0;
        using var prefs = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize");
        using var access = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Accessibility");
        var gui = new GuiInfo { size = (uint)Marshal.SizeOf<GuiInfo>() };
        var fg = GetForegroundWindow(); uint thread = GetWindowThreadProcessId(fg, out var pid); bool guiKnown = GetGUIThreadInfo(thread, ref gui);
        return new()
        {
            ["dpi"] = GetDpiForWindow(hwnd), ["os_locale"] = localeKnown ? locale.ToString() : null,
            ["system_uses_light_theme"] = prefs?.GetValue("SystemUsesLightTheme") is int system ? system : null,
            ["apps_use_light_theme"] = prefs?.GetValue("AppsUseLightTheme") is int app ? app : null,
            ["text_scale_percent"] = access?.GetValue("TextScaleFactor") is int scale ? scale : null,
            ["high_contrast"] = highKnown ? (high.flags & 1) != 0 : null,
            ["client_area_animation"] = motionKnown ? animation != 0 : null,
            ["foreground_hwnd"] = fg.ToInt64(), ["foreground_pid"] = pid,
            ["keyboard_focus_hwnd"] = guiKnown ? gui.focus.ToInt64() : null,
            ["measurement_scope"] = "OS preferences and HWND focus; not app locale/theme override, render backend, actual glyph font, AT task, or traversal proof"
        };
    }
}
