using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json.Nodes;

internal sealed class JabReader : IDisposable
{
    // JDK 9+ 64-bit IPC ABI: Windows long/BOOL/jint=32, JOBJECT64=64,
    // wchar_t=UTF-16. There are deliberately no mutation/action/focus imports.
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)] internal struct Context
    {
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 1024)] public string name;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 1024)] public string description;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)] public string role;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)] public string roleEn;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)] public string states;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)] public string statesEn;
        public int index, children, x, y, width, height, component, action, selection, text, interfaces;
    }
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)] internal struct TextAttributes
    {
        public int bold, italic, underline, strike, superscript, subscript;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)] public string background;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)] public string foreground;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)] public string family;
        public int size, alignment, bidi;
        public float firstIndent, leftIndent, rightIndent, spacing, above, below;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 1024)] public string full;
    }
    [StructLayout(LayoutKind.Sequential)] struct Message { public nint hwnd; public uint message; public nuint wparam; public nint lparam; public uint time; public int x, y; public uint extra; }
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate void Run();
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate int IsJava(nint hwnd);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate int Root(nint hwnd, out int vm, out long context);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate int Info(int vm, long c, out Context info);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate long Child(int vm, long c, int index);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate void Release(int vm, long c);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate int Attributes(int vm, long c, int index, out TextAttributes attrs);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate int Actions(int vm, long c, nint actions);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern nint LoadLibraryExW(string path, nint file, uint flags);
    [DllImport("kernel32.dll", CharSet = CharSet.Ansi)] static extern nint GetProcAddress(nint module, string name);
    [DllImport("kernel32.dll")] static extern bool FreeLibrary(nint module);
    [DllImport("user32.dll")] static extern bool PeekMessageW(out Message msg, nint hwnd, uint min, uint max, uint remove);
    [DllImport("user32.dll")] static extern bool TranslateMessage(ref Message msg);
    [DllImport("user32.dll")] static extern nint DispatchMessageW(ref Message msg);
    readonly nint library; readonly IsJava isJava; readonly Root root; readonly Info info; readonly Child child; readonly Release release; readonly Attributes attrs; readonly Actions actions;
    T Api<T>(string name) where T : Delegate { var p = GetProcAddress(library, name); if (p == 0) throw new IOException("missing JAB export: " + name); return Marshal.GetDelegateForFunctionPointer<T>(p); }
    internal JabReader(string exactDll)
    {
        if (IntPtr.Size != 8) throw new IOException("only JDK 9+ 64-bit JAB IPC is supported");
        library = LoadLibraryExW(exactDll, 0, 0x1100); if (library == 0) throw new IOException("JAB load failed (check DLL/process architecture); no PATH or legacy fallback");
        try
        {
            isJava = Api<IsJava>("isJavaWindow"); root = Api<Root>("getAccessibleContextFromHWND"); info = Api<Info>("getAccessibleContextInfo");
            child = Api<Child>("getAccessibleChildFromContext"); release = Api<Release>("releaseJavaObject"); attrs = Api<Attributes>("getAccessibleTextAttributes"); actions = Api<Actions>("getAccessibleActions");
            Api<Run>("Windows_run")(); var timer = Stopwatch.StartNew(); while (timer.ElapsedMilliseconds < 600) { Pump(); Thread.Sleep(10); }
        }
        catch { FreeLibrary(library); throw; }
    }
    static void Pump() { while (PeekMessageW(out var m, 0, 0, 0, 1)) { TranslateMessage(ref m); DispatchMessageW(ref m); } }
    internal JsonObject Read(nint hwnd)
    {
        Pump(); if (isJava(hwnd) == 0 || root(hwnd, out int vm, out long c) == 0 || c == 0) throw new IOException("actual JAB root unavailable; UIA Pane is not an empty Java semantics verdict");
        var nodes = new JsonArray(); bool partial = false; var clock = Stopwatch.StartNew();
        void Walk(long current, string path, int depth)
        {
            try
            {
                if (nodes.Count >= 2000 || depth > 40 || clock.ElapsedMilliseconds > 8000) { partial = true; return; }
                Pump(); if (info(vm, current, out var n) == 0) { partial = true; return; }
                var state = n.statesEn.Split(',', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries);
                var value = new JsonObject
                {
                    ["path"] = path, ["name"] = n.name, ["description"] = n.description, ["role"] = n.roleEn,
                    ["states"] = new JsonArray(state.Select(s => JsonValue.Create(s)).ToArray()), ["children_count"] = n.children,
                    ["enabled"] = state.Contains("enabled"), ["visible"] = state.Contains("showing"), ["focusable"] = state.Contains("focusable"), ["focused"] = state.Contains("focused"), ["selected"] = state.Contains("selected"),
                    ["bounds"] = new JsonObject { ["x"] = n.x, ["y"] = n.y, ["width"] = n.width, ["height"] = n.height },
                    ["accessible_text"] = n.text != 0, ["accessible_action"] = n.action != 0, ["accessible_interfaces"] = n.interfaces
                };
                if (n.text != 0 && attrs(vm, current, 0, out var a) != 0)
                    value["text_attributes"] = new JsonObject { ["font_family"] = a.family, ["font_size"] = a.size, ["foreground"] = a.foreground, ["background"] = a.background, ["bold"] = a.bold != 0, ["italic"] = a.italic != 0, ["physical_font_file_binding_verified"] = false };
                if (n.action != 0)
                {
                    nint buf = Marshal.AllocHGlobal(4 + 256 * 512);
                    try
                    {
                        if (actions(vm, current, buf) != 0)
                        {
                            int count = Marshal.ReadInt32(buf); if (count < 0 || count > 256) throw new IOException("invalid JAB action count");
                            var names = new JsonArray(); for (int i = 0; i < count; i++) names.Add(Marshal.PtrToStringUni(buf + 4 + i * 512, 256)?.Split('\0')[0]); value["actions"] = names;
                        }
                    }
                    finally { Marshal.FreeHGlobal(buf); }
                }
                nodes.Add(value); if (n.children < 0 || n.children > 100000) { partial = true; return; }
                for (int i = 0; i < n.children && !partial; i++) { long next = child(vm, current, i); if (next == 0) { partial = true; break; } Walk(next, path + "." + i, depth + 1); }
            }
            finally { release(vm, current); }
        }
        Walk(c, "0", 0);
        return new() { ["provider"] = "jab", ["status"] = partial ? "partial" : "observed", ["vm_id"] = vm, ["nodes"] = nodes, ["task_acceptance"] = false };
    }
    public void Dispose() { Pump(); FreeLibrary(library); }
}
