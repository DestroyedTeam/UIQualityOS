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
    internal static (JsonObject, nint) Tray(string name, Desktop.Rect icon)
    {
        Desktop.GetWindowThreadProcessId(Desktop.GetShellWindow(), out var actualShellPid);
        if (actualShellPid == 0) throw new IOException("actual shell process unavailable");
        var condition = new AndCondition(new PropertyCondition(AutomationElement.NameProperty, name), new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Button), new PropertyCondition(AutomationElement.IsOffscreenProperty, false));
        var hits = AutomationElement.RootElement.FindAll(TreeScope.Descendants, condition); var matches = new List<(AutomationElement, nint)>();
        foreach (AutomationElement item in hits)
        {
            var r = item.Current.BoundingRectangle;
            if (r.Left > icon.L || r.Top > icon.T || r.Right < icon.R || r.Bottom < icon.B) continue;
            using var shell = Process.GetProcessById(item.Current.ProcessId);
            if (shell.Id != actualShellPid || shell.SessionId != Process.GetCurrentProcess().SessionId) continue;
            var parent = item; nint host = 0;
            for (int i = 0; i < 40 && parent != null; i++, parent = TreeWalker.RawViewWalker.GetParent(parent))
                if (parent.Current.NativeWindowHandle != 0) { host = Desktop.GetAncestor(new nint(parent.Current.NativeWindowHandle), 2); break; }
            if (host != 0) matches.Add((item, host));
        }
        if (matches.Count != 1) throw new IOException("notification identifier/name/rectangle must identify exactly one Explorer-owned UIA button; no name-only attribution");
        var (element, root) = matches[0];
        return (new JsonObject { ["provider"] = "explorer-uia", ["status"] = "observed", ["nodes"] = new JsonArray(Node(element, "tray")), ["ownership_evidence"] = "OS Shell_NotifyIconGetRect with product-owned HWND and notification identifier, intersected with unique Explorer UIA button", ["icon_bounds"] = icon.Json(), ["task_acceptance"] = false }, root);
    }
}
