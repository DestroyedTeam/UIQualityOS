using System.Diagnostics;
using System.Globalization;
using System.Text.Json.Nodes;
using System.Windows.Automation;

internal static class UiaReader
{
    internal static JsonObject Node(AutomationElement node, string path)
    {
        var c = node.Current; var r = c.BoundingRectangle;
        return new()
        {
            ["path"] = path, ["runtime_id"] = string.Join(".", node.GetRuntimeId()), ["name"] = c.Name,
            ["automation_id"] = c.AutomationId, ["role"] = c.ControlType.ProgrammaticName, ["class_name"] = c.ClassName,
            ["process_id"] = c.ProcessId, ["native_hwnd"] = c.NativeWindowHandle,
            ["enabled"] = c.IsEnabled, ["visible"] = !c.IsOffscreen, ["focusable"] = c.IsKeyboardFocusable, ["focused"] = c.HasKeyboardFocus,
            ["bounds"] = new JsonObject { ["x"] = (long)Math.Round(r.X), ["y"] = (long)Math.Round(r.Y), ["width"] = (long)Math.Round(r.Width), ["height"] = (long)Math.Round(r.Height) },
            ["bounds_raw_screen_coordinates"] = new JsonObject { ["x"] = r.X.ToString("R", CultureInfo.InvariantCulture), ["y"] = r.Y.ToString("R", CultureInfo.InvariantCulture), ["width"] = r.Width.ToString("R", CultureInfo.InvariantCulture), ["height"] = r.Height.ToString("R", CultureInfo.InvariantCulture) },
            ["patterns"] = new JsonArray(node.GetSupportedPatterns().Select(p => JsonValue.Create(p.ProgrammaticName)).ToArray())
        };
    }
    internal static JsonObject Read(nint hwnd)
    {
        var nodes = new JsonArray(); var timer = Stopwatch.StartNew(); bool partial = false;
        void Walk(AutomationElement n, string path, int depth)
        {
            if (nodes.Count >= 2000 || depth > 40 || timer.ElapsedMilliseconds > 8000) { partial = true; return; }
            nodes.Add(Node(n, path)); int index = 0;
            for (var c = TreeWalker.RawViewWalker.GetFirstChild(n); c != null; c = TreeWalker.RawViewWalker.GetNextSibling(c)) { Walk(c, path + "." + index++, depth + 1); if (partial) break; }
        }
        Walk(AutomationElement.FromHandle(hwnd), "0", 0);
        return new() { ["provider"] = "uia", ["status"] = partial ? "partial" : "observed", ["nodes"] = nodes, ["task_acceptance"] = false };
    }
    internal static (JsonObject, nint) Tray(string name, Desktop.Rect icon, ProbeDiagnostics diagnostics)
    {
        Desktop.GetWindowThreadProcessId(Desktop.GetShellWindow(), out var actualShellPid);
        if (actualShellPid == 0) throw new IOException("actual shell process unavailable");
        using var self = Process.GetCurrentProcess(); int session = self.SessionId;
        var box = new TrayPolicy.Box(icon.L, icon.T, icon.R, icon.B);
        var roots = Desktop.ShellRoots((int)actualShellPid, icon, diagnostics);
        diagnostics.Write("uia.search_begin", new JsonObject { ["expected_name"] = name, ["expected_control_type"] = "ControlType.Button", ["actual_shell_pid"] = actualShellPid, ["observer_session"] = session, ["native_icon_rect"] = icon.Json(), ["overlapping_shell_roots"] = roots.Count, ["max_nodes"] = 2000, ["max_depth"] = 40, ["time_budget_ms"] = 8000, ["view"] = "RawViewWalker under OS-measured shell HWNDs; no global FindAll prefilter" });
        var timer = Stopwatch.StartNew(); int scanned = 0, exactNames = 0, buttons = 0, fullyContained = 0, recordedCandidates = 0;
        bool complete = true; var matches = new List<(AutomationElement Element, nint Host)>();
        var seen = new HashSet<string>(); var sessions = new Dictionary<int, int?>();
        int? Session(int pid)
        {
            if (sessions.TryGetValue(pid, out var value)) return value;
            try { using var p = Process.GetProcessById(pid); value = p.SessionId; }
            catch (Exception e) { complete = false; diagnostics.Write("uia.session_error", new JsonObject { ["pid"] = pid, ["error"] = ProbeDiagnostics.Error(e) }); value = null; }
            sessions[pid] = value; return value;
        }
        bool Budget(int depth)
        {
            if (scanned >= 2000 || depth > 40 || timer.ElapsedMilliseconds > 8000) { complete = false; return false; }
            return true;
        }
        void Walk(AutomationElement item, string path, int depth)
        {
            if (!Budget(depth)) return;
            try
            {
                scanned++;
                var c = item.Current; var r = c.BoundingRectangle;
                var b = new TrayPolicy.Box(r.Left, r.Top, r.Right, r.Bottom);
                bool isButton = c.ControlType == ControlType.Button, named = string.Equals(c.Name, name, StringComparison.Ordinal);
                if (named) exactNames++; if (isButton) buttons++; if (b.Contains(box)) fullyContained++;
                string runtimeId = string.Join(".", item.GetRuntimeId());
                var reasons = TrayPolicy.BaseRejections(name, c.Name, isButton, c.IsOffscreen, c.ProcessId, Session(c.ProcessId), (int)actualShellPid, session, b, box);
                var ancestors = new JsonArray(); nint host = 0; bool ancestorComplete = false;
                if (reasons.Count == 0)
                {
                    var parent = item;
                    for (int i = 0; i < 40 && parent != null; i++, parent = TreeWalker.RawViewWalker.GetParent(parent))
                    {
                        if (timer.ElapsedMilliseconds > 8000) { complete = false; break; }
                        var a = parent.Current;
                        ancestors.Add(new JsonObject { ["depth"] = i, ["name"] = a.Name, ["control_type"] = a.ControlType.ProgrammaticName, ["pid"] = a.ProcessId, ["native_hwnd"] = a.NativeWindowHandle });
                        if (a.NativeWindowHandle != 0) { host = Desktop.GetAncestor(new nint(a.NativeWindowHandle), 2); ancestorComplete = true; break; }
                    }
                    Desktop.GetWindowThreadProcessId(host, out var hostPid);
                    if (!ancestorComplete) complete = false;
                    reasons.AddRange(TrayPolicy.HostRejections(host.ToInt64(), host == 0 ? null : (int)hostPid, host == 0 ? null : Session((int)hostPid), (int)actualShellPid, session, ancestorComplete));
                }
                if (string.IsNullOrEmpty(runtimeId)) reasons.Add("runtime_id_unavailable");
                bool duplicate = !string.IsNullOrEmpty(runtimeId) && !seen.Add(runtimeId);
                if (named || isButton || b.Overlaps(box))
                {
                    if (recordedCandidates++ < 256)
                        diagnostics.Write("uia.candidate", new JsonObject {
                            ["path"] = path, ["runtime_id"] = runtimeId, ["duplicate_runtime_id"] = duplicate,
                            ["name"] = c.Name, ["control_type"] = c.ControlType.ProgrammaticName, ["class_name"] = c.ClassName, ["automation_id"] = c.AutomationId,
                            ["pid"] = c.ProcessId, ["session"] = Session(c.ProcessId), ["offscreen"] = c.IsOffscreen,
                            ["rect"] = new JsonObject { ["left"] = r.Left.ToString("R", CultureInfo.InvariantCulture), ["top"] = r.Top.ToString("R", CultureInfo.InvariantCulture), ["right"] = r.Right.ToString("R", CultureInfo.InvariantCulture), ["bottom"] = r.Bottom.ToString("R", CultureInfo.InvariantCulture) },
                            ["ancestor_state"] = ancestors.Count == 0 ? "not_inspected_due_to_base_filters" : ancestorComplete ? "native_root_found" : "incomplete",
                            ["ancestors"] = ancestors, ["native_root"] = host == 0 ? null : Desktop.WindowFacts(host),
                            ["rejection_reasons"] = new JsonArray(reasons.Select(v => JsonValue.Create(v)).ToArray()), ["candidate_matches_identity"] = reasons.Count == 0 && !duplicate });
                }
                if (reasons.Count == 0 && !duplicate) matches.Add((item, host));
                int childIndex = 0;
                for (var child = TreeWalker.RawViewWalker.GetFirstChild(item); child != null; child = TreeWalker.RawViewWalker.GetNextSibling(child))
                {
                    Walk(child, path + "." + childIndex++, depth + 1); if (!complete) break;
                }
            }
            catch (Exception e) { complete = false; diagnostics.Write("uia.node_error", new JsonObject { ["path"] = path, ["error"] = ProbeDiagnostics.Error(e) }); }
        }
        foreach (var hwnd in roots)
        {
            if (!complete || !Budget(0)) break;
            diagnostics.Write("uia.root_walk_begin", new JsonObject { ["hwnd"] = hwnd.ToInt64() });
            try { Walk(AutomationElement.FromHandle(hwnd), "hwnd-" + hwnd.ToInt64(), 0); }
            catch (Exception e) { complete = false; diagnostics.Write("uia.root_error", new JsonObject { ["hwnd"] = hwnd.ToInt64(), ["error"] = ProbeDiagnostics.Error(e) }); }
        }
        diagnostics.Write("uia.search_result", new JsonObject { ["complete"] = complete, ["nodes_scanned"] = scanned, ["exact_name_hits"] = exactNames, ["button_hits"] = buttons, ["rect_contains_icon_hits"] = fullyContained, ["exact_matches"] = matches.Count, ["candidate_records_omitted"] = Math.Max(0, recordedCandidates - 256), ["elapsed_ms"] = timer.ElapsedMilliseconds });
        TrayPolicy.RequireUnique(matches.Count, complete);
        var (element, root) = matches[0];
        return (new JsonObject { ["provider"] = "explorer-uia", ["status"] = "observed", ["nodes"] = new JsonArray(Node(element, "tray")), ["ownership_evidence"] = "OS product-owned HWND + notification UID rectangle, exact name/Button/onscreen/containing rectangle, actual shell PID/session and shell-owned native ancestor", ["icon_bounds"] = icon.Json(), ["task_acceptance"] = false }, root);
    }
}
