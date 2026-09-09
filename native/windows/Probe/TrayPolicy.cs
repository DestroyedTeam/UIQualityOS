using System.Text.Json.Nodes;

internal sealed class TrayMatchException : IOException
{
    internal bool Complete { get; }
    internal int Matches { get; }
    internal TrayMatchException(int count, bool complete) : base($"notification identity search: complete={complete}, exact_matches={count}; see diagnostics.jsonl; no name-only or partial-search attribution") { Complete = complete; Matches = count; }
}

// Pure decision code shared by the native collector and host protocol tests.
// This never supplies a missing OS fact or turns a partial search into a match.
internal static class TrayPolicy
{
    internal readonly record struct Box(double Left, double Top, double Right, double Bottom)
    {
        internal bool Valid => double.IsFinite(Left) && double.IsFinite(Top) && double.IsFinite(Right) && double.IsFinite(Bottom) && Right > Left && Bottom > Top;
        internal bool Contains(Box b) => Valid && b.Valid && Left <= b.Left && Top <= b.Top && Right >= b.Right && Bottom >= b.Bottom;
        internal bool Overlaps(Box b) => Valid && b.Valid && Left < b.Right && Right > b.Left && Top < b.Bottom && Bottom > b.Top;
    }
    internal static uint[] DiscoveryIds(JsonObject identifier)
    {
        var keys = new[] { "owner_hwnd", "uid", "guid", "name" };
        Canonical.Keys(identifier, identifier.ContainsKey("discovery_uids") ? keys.Append("discovery_uids").ToArray() : keys);
        if (!identifier.ContainsKey("discovery_uids")) return Enumerable.Range(0, 32).Select(v => (uint)v).ToArray();
        if (identifier["owner_hwnd"] != null || identifier["uid"] != null || identifier["guid"] != null) throw new IOException("discovery UID hints cannot accompany an explicit identifier");
        var array = identifier["discovery_uids"]!.AsArray();
        if (array.Count < 1 || array.Count > 32) throw new IOException("discovery needs 1-32 explicit UID hints");
        var ids = array.Select(v => v!.GetValue<uint>()).ToArray();
        if (ids.Distinct().Count() != ids.Length) throw new IOException("duplicate discovery UID hints");
        return ids;
    }
    internal static (long Owner, uint Id)[] DiscoveryPairs(IEnumerable<long> owners, uint[] ids)
    {
        var windows = owners.Distinct().Take(129).ToArray();
        if (windows.Length > 128 || windows.Any(v => v == 0) || ids.Length < 1 || ids.Length > 32 || ids.Distinct().Count() != ids.Length) throw new IOException("bounded discovery needs at most 128 product windows and 32 distinct UID hints; use an exact identifier when exceeded");
        return windows.SelectMany(h => ids.Select(id => (h, id))).ToArray();
    }
    internal static List<string> BaseRejections(string expectedName, string name, bool button, bool offscreen, int pid, int? session, int shellPid, int observerSession, Box element, Box icon)
    {
        var reasons = new List<string>();
        if (!string.Equals(name, expectedName, StringComparison.Ordinal)) reasons.Add("name_not_exact");
        if (!button) reasons.Add("control_type_not_button");
        if (offscreen) reasons.Add("offscreen");
        if (!element.Valid) reasons.Add("uia_rectangle_nonfinite_or_empty");
        else if (!element.Contains(icon)) reasons.Add("uia_rectangle_does_not_contain_native_icon");
        if (pid != shellPid) reasons.Add("uia_pid_not_actual_shell");
        if (session == null) reasons.Add("uia_session_unavailable");
        else if (session != observerSession) reasons.Add("uia_session_mismatch");
        return reasons;
    }
    internal static List<string> HostRejections(long host, int? pid, int? session, int shellPid, int observerSession, bool complete)
    {
        var reasons = new List<string>();
        if (!complete) reasons.Add("ancestor_search_incomplete");
        if (host == 0) reasons.Add("native_ancestor_root_unavailable");
        if (pid != shellPid) reasons.Add("native_ancestor_pid_not_actual_shell");
        if (session == null) reasons.Add("native_ancestor_session_unavailable");
        else if (session != observerSession) reasons.Add("native_ancestor_session_mismatch");
        return reasons;
    }
    internal static void RequireUnique(int count, bool complete)
    {
        if (!complete || count != 1) throw new TrayMatchException(count, complete);
    }
}
