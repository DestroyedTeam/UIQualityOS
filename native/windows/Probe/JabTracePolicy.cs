using System.Diagnostics;
using System.Text.Json.Nodes;

internal static class JabTracePolicy
{
    internal const int MaxEvents = 64, MaxQueries = 512, MaxRecords = 2048, MaxBytes = 4 * 1024 * 1024, PollMs = 250, MaxPollGapMs = 500;
    internal static readonly IReadOnlyDictionary<string, string> Setters = new Dictionary<string, string>(StringComparer.Ordinal)
    {
        ["focus_gained"] = "setFocusGainedFP", ["focus_lost"] = "setFocusLostFP",
        ["active_descendent"] = "setPropertyActiveDescendentChangeFP", ["caret"] = "setPropertyCaretChangeFP",
        ["text"] = "setPropertyTextChangeFP", ["selection"] = "setPropertySelectionChangeFP"
    };
    internal static int Spec(JsonObject request)
    {
        if (Canonical.Text(request, "schema_version") != "uios.windows-probe-request/v0.14" ||
            Canonical.Text(request, "provider") != "jab" || request["samples"]!.GetValue<int>() != 1 ||
            request["hwnd"]!.GetValue<long>() <= 0 || request["pid"]!.GetValue<int>() <= 0 ||
            request.ContainsKey("motion_capture") || request.ContainsKey("presentation_capture") || request.ContainsKey("event_duration_ms") ||
            (request["font_files"] is JsonArray fonts && fonts.Count != 0))
            throw new IOException("standalone v0.14 JAB trace required; no pixel/motion/WinEvent mixing");
        var spec = request["jab_trace"]!.AsObject(); Canonical.Keys(spec, "duration_ms");
        int ms = spec["duration_ms"]!.GetValue<int>();
        if (ms < 1000 || ms > 5000) throw new IOException("JAB trace duration must be 1000-5000 ms");
        return ms;
    }
    internal static IEnumerable<long> References(JabEvent e)
    {
        // Do not Distinct(): equal handle values can still be separate acquisitions.
        foreach (long c in new[] { e.Event, e.Source, e.Old, e.New }) if (c != 0) yield return c;
    }
    internal static string Hex(long c) => unchecked((ulong)c).ToString("x16");
    internal static string Utf16(string? value)
    {
        var s = value ?? ""; var raw = new byte[s.Length * 2];
        for (int i = 0; i < s.Length; i++) { raw[2 * i] = (byte)s[i]; raw[2 * i + 1] = (byte)(s[i] >> 8); }
        return Convert.ToBase64String(raw);
    }
}

// Flush-before-call preserves the pending API if a provider hangs and the
// external watchdog terminates the probe. A partial journal never passes.
internal sealed class JabTraceJournal : IDisposable
{
    internal const string Filename = "jab-trace.jsonl";
    readonly FileStream stream; readonly string path; readonly Func<long> now;
    int sequence; bool closed; long last;
    internal long Frequency { get; }
    internal JabTraceJournal(string output, JsonObject request, Func<long>? now = null, long? frequency = null)
    {
        int duration = JabTracePolicy.Spec(request);
        this.now = now ?? Stopwatch.GetTimestamp; Frequency = frequency ?? Stopwatch.Frequency;
        if (Frequency <= 0) throw new IOException("invalid QPC frequency");
        path = Path.Combine(output, Filename); stream = new(path, FileMode.CreateNew, FileAccess.Write, FileShare.Read);
        try { Add("header", new JsonObject { ["request_sha256"] = Canonical.Sha(Canonical.Bytes(request)),
            ["pid"] = request["pid"]!.DeepClone(), ["hwnd"] = request["hwnd"]!.DeepClone(),
            ["duration_ms"] = duration, ["qpc_frequency"] = Frequency,
            ["max_events"] = JabTracePolicy.MaxEvents, ["max_queries"] = JabTracePolicy.MaxQueries,
            ["poll_ms"] = JabTracePolicy.PollMs, ["max_poll_gap_ms"] = JabTracePolicy.MaxPollGapMs, ["physical_font_file_binding_verified"] = false,
            ["glyph_identity_verified"] = false, ["rendered_resource_binding_verified"] = false,
            ["at_speech_observed"] = false, ["input_injected"] = false }); }
        catch { stream.Dispose(); throw; }
    }
    internal long Add(string kind, JsonObject data)
    {
        lock (this)
        {
            if (closed) throw new IOException("JAB journal already closed");
            long stamp = now(); if (stamp <= 0 || stamp < last) throw new IOException("nonmonotonic JAB QPC");
            var raw = Canonical.Bytes(new JsonObject { ["schema_version"] = "uios.jab-trace-record/v0.14",
                ["sequence"] = sequence, ["qpc"] = stamp, ["kind"] = kind, ["data"] = data,
                ["release_authoritative"] = false, ["machine_parity_passed"] = false, ["release_eligible"] = false });
            if (sequence >= JabTracePolicy.MaxRecords || stream.Length + raw.Length > JabTracePolicy.MaxBytes)
                throw new IOException("JAB journal record/byte budget exhausted");
            stream.Write(raw); stream.Flush(true); sequence++; last = stamp; return stamp;
        }
    }
    internal JsonObject Seal()
    {
        Dispose(); return new() { ["path"] = Filename, ["sha256"] = Canonical.Sha(File.ReadAllBytes(path)) };
    }
    public void Dispose() { lock (this) { if (!closed) { stream.Dispose(); closed = true; } } }
}
