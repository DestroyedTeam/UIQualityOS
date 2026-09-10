using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json.Nodes;

internal sealed partial class JabReader : IDisposable
{
    // JDK 9+ 64-bit IPC ABI: Windows long/BOOL/jint=32, JOBJECT64=64,
    // wchar_t=UTF-16. There are no mutation, action-execution, or focus-setting imports.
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
    // Verified against OpenJDK's AccessBridgeCalls.h/AccessBridgePackages.h:
    // https://github.com/openjdk/jdk/tree/master/src/jdk.accessibility/windows/native/include/bridge
    [StructLayout(LayoutKind.Sequential)] internal struct TextInfo
    {
        public int charCount, caretIndex, indexAtPoint;
    }
    [StructLayout(LayoutKind.Sequential)] internal struct TextSelection
    {
        public int start, end;
        [MarshalAs(UnmanagedType.ByValArray, SizeConst = 1024, ArraySubType = UnmanagedType.U2)] public ushort[] text;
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
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate int TextDetails(int vm, long c, out TextInfo info, int x, int y);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate int TextRange(int vm, long c, int start, int end, nint buffer, short len);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate int SelectionDetails(int vm, long c, out TextSelection selection);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate int SameObject(int vm, long first, long second);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern nint LoadLibraryExW(string path, nint file, uint flags);
    [DllImport("kernel32.dll", CharSet = CharSet.Ansi)] static extern nint GetProcAddress(nint module, string name);
    [DllImport("kernel32.dll")] static extern bool FreeLibrary(nint module);
    [DllImport("user32.dll")] static extern bool PeekMessageW(out Message msg, nint hwnd, uint min, uint max, uint remove);
    [DllImport("user32.dll")] static extern bool TranslateMessage(ref Message msg);
    [DllImport("user32.dll")] static extern nint DispatchMessageW(ref Message msg);
    readonly nint library; readonly IsJava isJava; readonly Root root; readonly Info info; readonly Child child; readonly Release release; readonly Attributes attrs; readonly Actions actions;
    readonly TextDetails? textInfo; readonly TextRange? textRange; readonly SelectionDetails? textSelection;
    readonly Root? focus; readonly SameObject? sameObject;
    T Api<T>(string name) where T : Delegate { var p = GetProcAddress(library, name); if (p == 0) throw new IOException("missing JAB export: " + name); return Marshal.GetDelegateForFunctionPointer<T>(p); }
    T? OptionalApi<T>(string name) where T : Delegate { var p = GetProcAddress(library, name); return p == 0 ? null : Marshal.GetDelegateForFunctionPointer<T>(p); }
    internal JabReader(string exactDll)
    {
        if (IntPtr.Size != 8) throw new IOException("only JDK 9+ 64-bit JAB IPC is supported");
        library = LoadLibraryExW(exactDll, 0, 0x1100); if (library == 0) throw new IOException("JAB load failed (check DLL/process architecture); no PATH or legacy fallback");
        try
        {
            isJava = Api<IsJava>("isJavaWindow"); root = Api<Root>("getAccessibleContextFromHWND"); info = Api<Info>("getAccessibleContextInfo");
            child = Api<Child>("getAccessibleChildFromContext"); release = Api<Release>("releaseJavaObject"); attrs = Api<Attributes>("getAccessibleTextAttributes"); actions = Api<Actions>("getAccessibleActions");
            textInfo = OptionalApi<TextDetails>("getAccessibleTextInfo"); textRange = OptionalApi<TextRange>("getAccessibleTextRange");
            textSelection = OptionalApi<SelectionDetails>("getAccessibleTextSelectionInfo");
            focus = OptionalApi<Root>("getAccessibleContextWithFocus"); sameObject = OptionalApi<SameObject>("isSameObject");
            Api<Run>("Windows_run")(); var timer = Stopwatch.StartNew(); while (timer.ElapsedMilliseconds < 600) { Pump(); Thread.Sleep(10); }
        }
        catch { FreeLibrary(library); throw; }
    }
    static void Pump()
    {
        // Do not let a busy message queue create an unbounded managed pump.
        // A blocking dispatch/JAB call remains subject to the external watchdog.
        for (int i = 0; i < 64 && PeekMessageW(out var m, 0, 0, 0, 1); i++) { TranslateMessage(ref m); DispatchMessageW(ref m); }
    }
    internal JsonObject Read(nint hwnd)
    {
        var nodes = new JsonArray(); bool partial = false; var clock = Stopwatch.StartNew(); var budget = new JabObservationPolicy.Budget();
        var reasons = new HashSet<string>(StringComparer.Ordinal); var focusMatches = new JsonArray();
        bool Query()
        {
            // These captured locals are initialized before the first invocation;
            // recursive Walk/local-function flow is not tracked by nullable flow.
            Pump(); bool allowed = budget!.TryQuery(clock!.ElapsedMilliseconds);
            if (!allowed) { partial = true; reasons!.Add("query_or_time_budget_exhausted"); }
            return allowed;
        }
        void AfterQuery()
        {
            budget!.AfterQuery(clock!.ElapsedMilliseconds);
            if (budget.QueryBudgetExhausted) { partial = true; reasons!.Add("query_time_budget_exhausted"); }
        }
        if (!Query()) throw new IOException("JAB query budget exhausted before root");
        int javaResult = isJava(hwnd); AfterQuery();
        if (javaResult == 0 || !Query()) throw new IOException("actual JAB root unavailable; UIA Pane is not an empty Java semantics verdict");
        int rootResult = root(hwnd, out int vm, out long c); AfterQuery();
        if (rootResult == 0 || c == 0)
        {
            if (c != 0) release(vm, c);
            throw new IOException("actual JAB root unavailable; UIA Pane is not an empty Java semantics verdict");
        }
        JsonObject Focus(out int focusVm, out long focusedContext)
        {
            focusVm = 0; focusedContext = 0; int? returned = null;
            long started = clock.ElapsedMilliseconds;
            if (focus is not null && Query()) { returned = focus(hwnd, out focusVm, out focusedContext); AfterQuery(); }
            string status = JabObservationPolicy.FocusStatus(focus is not null, returned, vm, focusVm, focusedContext);
            var result = new JsonObject
            {
                ["source"] = "getAccessibleContextWithFocus", ["status"] = status, ["api_return"] = returned,
                ["requested_hwnd"] = hwnd.ToInt64(), ["vm_id"] = returned is null ? null : focusVm,
                ["context_jobject64_hex"] = returned is null ? null : unchecked((ulong)focusedContext).ToString("x16"),
                ["started_elapsed_ms"] = started, ["completed_elapsed_ms"] = clock.ElapsedMilliseconds,
                ["identity_scope"] = "this capture only; numeric handles do not prove Java object equality"
            };
            if (JabObservationPolicy.Incomplete(result)) { partial = true; reasons.Add("virtual_focus_" + status); }
            return result;
        }
        void Text(long current, Context n, JsonObject value)
        {
            if (n.text == 0)
            {
                value["text_content"] = JabObservationPolicy.Missing("getAccessibleTextInfo/getAccessibleTextRange", "not_supported", "AccessibleContextInfo.accessibleText is FALSE; name/description are not text content");
                value["text_selection"] = JabObservationPolicy.Missing("getAccessibleTextSelectionInfo", "not_supported", "AccessibleContextInfo.accessibleText is FALSE");
                return;
            }
            if (!budget.TryTextNode())
            {
                value["text_content"] = JabObservationPolicy.Missing("getAccessibleTextInfo/getAccessibleTextRange", "budget_exhausted", "bounded text node limit");
                value["text_selection"] = JabObservationPolicy.Missing("getAccessibleTextSelectionInfo", "budget_exhausted", "bounded text node limit");
                partial = true; reasons.Add("text_node_budget_exhausted"); return;
            }
            var content = JabObservationPolicy.Missing("getAccessibleTextInfo/getAccessibleTextRange", "unavailable", "getAccessibleTextInfo export unavailable");
            var selection = JabObservationPolicy.Missing("getAccessibleTextSelectionInfo", "unavailable", "text info unavailable; selection cannot be range-checked");
            value["text_content"] = content; value["text_selection"] = selection;
            if (textInfo is null) { partial = true; reasons.Add("text_info_export_unavailable"); return; }
            if (!Query()) { content["status"] = "budget_exhausted"; selection["status"] = "budget_exhausted"; return; }
            int gotInfo = textInfo(vm, current, out var t, n.x, n.y); AfterQuery();
            content["info_api_return"] = gotInfo; content["sample_point"] = new JsonObject { ["x"] = n.x, ["y"] = n.y };
            if (gotInfo == 0)
            {
                content["status"] = "failed"; content["reason"] = "getAccessibleTextInfo returned FALSE; empty text is not inferred";
                partial = true; reasons.Add("text_info_failed"); return;
            }
            content["char_count"] = t.charCount; content["caret_index"] = t.caretIndex; content["index_at_point"] = t.indexAtPoint;
            if (!JabObservationPolicy.ValidTextInfo(t.charCount, t.caretIndex, t.indexAtPoint))
            {
                content["status"] = "partial"; content["reason"] = "invalid AccessibleTextInfo indices";
                partial = true; reasons.Add("text_info_invalid"); return;
            }
            if (t.charCount == 0)
            {
                content["status"] = "empty"; content["reason"] = null; content["text"] = "";
                content["text_utf16le_base64"] = ""; content["captured_utf16_units"] = 0; content["truncated"] = false;
                content["range"] = JabObservationPolicy.Missing("getAccessibleTextRange", "not_required", "observed charCount == 0; invalid [0,-1] range not called");
            }
            else if (textRange is null)
            {
                content["status"] = "unavailable"; content["reason"] = "getAccessibleTextRange export unavailable";
            }
            else
            {
                var plan = JabObservationPolicy.PlanRange(t.charCount, budget.RemainingTextUnits);
                if (plan is null || !budget.ReserveText(plan.Value.BufferUnits) || !Query())
                {
                    content["status"] = "budget_exhausted"; content["reason"] = "bounded text/IPC budget exhausted";
                }
                else
                {
                    var range = plan.Value; var raw = new short[range.BufferUnits]; Array.Fill(raw, unchecked((short)0xFFFF));
                    nint buffer = Marshal.AllocHGlobal(raw.Length * 2);
                    try
                    {
                        Marshal.Copy(raw, 0, buffer, raw.Length);
                        int gotRange = textRange(vm, current, range.Start, range.EndInclusive, buffer, range.BufferUnits); AfterQuery();
                        Marshal.Copy(buffer, raw, 0, raw.Length);
                        var measured = JabObservationPolicy.RangeResult(gotRange, range, raw.Select(v => unchecked((ushort)v)).ToArray());
                        content["range"] = measured;
                        foreach (string key in new[] { "status", "reason", "text", "text_utf16le_base64", "captured_utf16_units", "truncated" })
                            content[key] = measured[key]?.DeepClone();
                    }
                    finally { Marshal.FreeHGlobal(buffer); }
                }
            }
            if (textSelection is null) selection["reason"] = "getAccessibleTextSelectionInfo export unavailable";
            else if (!budget.ReserveText(JabObservationPolicy.SelectionBufferUnits) || !Query())
            {
                selection["status"] = "budget_exhausted"; selection["reason"] = "bounded selection/IPC budget exhausted";
            }
            else
            {
                int gotSelection = textSelection(vm, current, out var s); AfterQuery();
                selection = JabObservationPolicy.SelectionResult(gotSelection, s.start, s.end, t.charCount,
                    s.text ?? new ushort[JabObservationPolicy.SelectionBufferUnits]);
                value["text_selection"] = selection;
            }
            // The range and selection calls are sequential, not an atomic snapshot.
            // Equal counts do not certify equal content or task acceptance.
            var stability = new JsonObject { ["status"] = "budget_exhausted", ["atomic_snapshot"] = false };
            content["post_read_info"] = stability;
            if (Query())
            {
                int gotAfter = textInfo(vm, current, out var after, n.x, n.y); AfterQuery(); stability["api_return"] = gotAfter;
                if (gotAfter != 0)
                {
                    stability["char_count"] = after.charCount; stability["caret_index"] = after.caretIndex; stability["index_at_point"] = after.indexAtPoint;
                    bool same = JabObservationPolicy.ValidTextInfo(after.charCount, after.caretIndex, after.indexAtPoint) &&
                        t.charCount == after.charCount && t.caretIndex == after.caretIndex;
                    stability["status"] = same ? "counts_and_caret_stable" : "changed_or_invalid";
                    if (!same) { partial = true; reasons.Add("text_changed_during_capture"); }
                }
                else { stability["status"] = "failed"; partial = true; reasons.Add("text_post_read_failed"); }
            }
            if (JabObservationPolicy.Incomplete(content) || JabObservationPolicy.Incomplete(selection))
            { partial = true; reasons.Add("text_or_selection_incomplete"); }
            if (t.charCount > 0 && Query())
            {
                int gotAttrs = attrs(vm, current, 0, out var a); AfterQuery();
                value["text_attributes"] = gotAttrs == 0 ? new JsonObject { ["source"] = "getAccessibleTextAttributes", ["status"] = "failed", ["api_return"] = gotAttrs, ["physical_font_file_binding_verified"] = false } :
                    new JsonObject { ["source"] = "getAccessibleTextAttributes", ["status"] = "observed", ["api_return"] = gotAttrs, ["index"] = 0, ["font_family"] = a.family, ["font_size"] = a.size, ["foreground"] = a.foreground, ["background"] = a.background, ["bold"] = a.bold != 0, ["italic"] = a.italic != 0, ["physical_font_file_binding_verified"] = false };
                if (gotAttrs == 0) { partial = true; reasons.Add("text_attributes_failed"); }
            }
        }
        int beforeVm = 0, afterVm = 0; long beforeContext = 0, afterContext = 0;
        JsonObject? before = null, afterFocus = null; bool rootWalkStarted = false;
        void Walk(long current, string path, int depth)
        {
            try
            {
                if (nodes.Count >= JabObservationPolicy.MaxNodes || depth > JabObservationPolicy.MaxDepth) { partial = true; reasons.Add("tree_limit"); return; }
                if (!Query()) return;
                int gotNode = info(vm, current, out var n); AfterQuery();
                if (gotNode == 0) { partial = true; reasons.Add("context_info_failed"); return; }
                var state = (n.statesEn ?? "").Split(',', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries);
                var value = new JsonObject
                {
                    ["path"] = path, ["name"] = n.name, ["description"] = n.description, ["role"] = n.roleEn,
                    ["role_localized_raw"] = n.role, ["role_en_raw"] = n.roleEn,
                    ["states_localized_raw"] = n.states, ["states_en_raw"] = n.statesEn,
                    ["literal_fields_may_be_truncated"] = new JsonObject
                    {
                        ["name"] = n.name?.Length >= 1023, ["description"] = n.description?.Length >= 1023,
                        ["role_localized"] = n.role?.Length >= 255, ["role_en"] = n.roleEn?.Length >= 255,
                        ["states_localized"] = n.states?.Length >= 255, ["states_en"] = n.statesEn?.Length >= 255
                    },
                    ["context_jobject64_hex"] = unchecked((ulong)current).ToString("x16"),
                    ["states"] = new JsonArray(state.Select(s => JsonValue.Create(s)).ToArray()), ["children_count"] = n.children,
                    ["enabled"] = state.Contains("enabled"), ["visible"] = state.Contains("showing"), ["focusable"] = state.Contains("focusable"), ["focused"] = state.Contains("focused"), ["selected"] = state.Contains("selected"),
                    ["bounds"] = new JsonObject { ["x"] = n.x, ["y"] = n.y, ["width"] = n.width, ["height"] = n.height },
                    ["accessible_text"] = n.text != 0, ["accessible_action"] = n.action != 0, ["accessible_interfaces"] = n.interfaces
                };
                int? same = null;
                if (sameObject is not null && JabObservationPolicy.CanCompareFocus(before!["status"]!.GetValue<string>(), vm, beforeVm, beforeContext) && Query())
                {
                    same = sameObject(vm, current, beforeContext); AfterQuery(); if (same != 0) focusMatches.Add(path);
                }
                value["virtual_focus_match_before"] = new JsonObject { ["source"] = "isSameObject", ["api_return"] = same, ["status"] = JabObservationPolicy.SameObjectStatus(same) };
                Text(current, n, value);
                if (n.action != 0 && Query())
                {
                    nint buf = Marshal.AllocHGlobal(4 + 256 * 512);
                    try
                    {
                        int gotActions = actions(vm, current, buf); AfterQuery();
                        if (gotActions != 0)
                        {
                            int count = Marshal.ReadInt32(buf); if (count < 0 || count > 256) throw new IOException("invalid JAB action count");
                            var names = new JsonArray(); for (int i = 0; i < count; i++) names.Add(Marshal.PtrToStringUni(buf + 4 + i * 512, 256)?.Split('\0')[0]); value["actions"] = names;
                        }
                        else { partial = true; reasons.Add("actions_read_failed"); }
                    }
                    finally { Marshal.FreeHGlobal(buf); }
                }
                nodes.Add(value); if (n.children < 0 || n.children > 100000) { partial = true; reasons.Add("invalid_child_count"); return; }
                for (int i = 0; i < n.children; i++)
                {
                    if (nodes.Count >= JabObservationPolicy.MaxNodes || depth >= JabObservationPolicy.MaxDepth || !Query())
                    { partial = true; reasons.Add("tree_or_query_limit"); break; }
                    long next = child(vm, current, i); AfterQuery();
                    if (next == 0) { partial = true; reasons.Add("child_unavailable"); break; }
                    Walk(next, path + "." + i, depth + 1);
                }
            }
            finally { release(vm, current); }
        }
        try
        {
            before = Focus(out beforeVm, out beforeContext);
            rootWalkStarted = true; Walk(c, "0", 0);
            afterFocus = Focus(out afterVm, out afterContext); int? sameFocus = null;
            if (sameObject is not null && JabObservationPolicy.CanCompareFocus(before["status"]!.GetValue<string>(), vm, beforeVm, beforeContext) &&
                JabObservationPolicy.CanCompareFocus(afterFocus["status"]!.GetValue<string>(), vm, afterVm, afterContext) && Query())
            { sameFocus = sameObject(vm, beforeContext, afterContext); AfterQuery(); }
            string focusStability = JabObservationPolicy.SameObjectStatus(sameFocus);
            if (sameFocus == 0) { partial = true; reasons.Add("focus_changed_or_identity_query_failed"); }
            if (before["status"]!.GetValue<string>() != afterFocus["status"]!.GetValue<string>())
            { partial = true; reasons.Add("focus_availability_changed"); }
            if (sameObject is null) { partial = true; reasons.Add("same_object_export_unavailable"); }
            if (before["status"]!.GetValue<string>() == "observed" && focusMatches.Count == 0)
            { partial = true; reasons.Add("focused_object_not_bound_to_captured_tree"); }
            return new()
            {
                ["provider"] = "jab", ["schema_version"] = "uios.jab-observation/v0.12", ["status"] = partial || budget.Exhausted ? "partial" : "observed",
                ["vm_id"] = vm, ["nodes"] = nodes,
                ["virtual_focus"] = new JsonObject
                {
                    ["before"] = before, ["after"] = afterFocus, ["matching_before_paths"] = focusMatches,
                    ["stability"] = focusStability, ["is_same_object_api_return"] = sameFocus,
                    ["source"] = "JAB virtual object queries, not HWND focus or AT speech",
                    ["continuous_focus_trace"] = false, ["task_acceptance"] = false
                },
                ["limits"] = new JsonObject
                {
                    ["max_nodes"] = JabObservationPolicy.MaxNodes, ["max_depth"] = JabObservationPolicy.MaxDepth,
                    ["max_query_calls"] = JabObservationPolicy.MaxQueryCalls, ["query_calls"] = budget.Queries,
                    ["max_duration_ms"] = JabObservationPolicy.MaxDurationMs, ["elapsed_ms"] = clock.ElapsedMilliseconds,
                    ["max_text_nodes"] = JabObservationPolicy.MaxTextNodes, ["text_nodes"] = budget.TextNodes,
                    ["max_text_utf16_units"] = JabObservationPolicy.MaxTextUnits, ["reserved_text_utf16_units"] = budget.ReservedTextUnits,
                    ["max_range_utf16_units"] = JabObservationPolicy.MaxRangeUnits, ["single_call_timeout"] = "external process watchdog; no synthetic observed result",
                    ["release_calls_exempt_from_query_budget"] = true, ["atomic_snapshot"] = false
                },
                ["incomplete_reasons"] = new JsonArray(reasons.Order(StringComparer.Ordinal).Select(s => JsonValue.Create(s)).ToArray()),
                ["task_acceptance"] = false, ["at_task_passed"] = false, ["physical_font_file_binding_verified"] = false,
                ["release_authoritative"] = false, ["machine_parity_passed"] = false, ["release_eligible"] = false
            };
        }
        finally
        {
            // Each successful acquisition owns a separate JVM reference even
            // when numeric handles match. Foreign VM handles are never queried;
            // release them only with the actual VM ID returned by that call.
            try { if (!rootWalkStarted) release(vm, c); }
            finally { try { if (beforeContext != 0) release(beforeVm, beforeContext); } finally { if (afterContext != 0) release(afterVm, afterContext); } }
        }
    }
    public void Dispose() { Pump(); FreeLibrary(library); }
}
