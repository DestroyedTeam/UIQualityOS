using System.Diagnostics;
using System.Text.Json.Nodes;

internal sealed class ProbeDiagnostics : IDisposable
{
    internal const string Filename = "diagnostics.jsonl";
    readonly FileStream stream;
    readonly Stopwatch clock = Stopwatch.StartNew();
    readonly int maxRecords, maxBytes;
    int records;
    bool capped;
    internal ProbeDiagnostics(string output, int maxRecords = 768, int maxBytes = 4 * 1024 * 1024)
    {
        if (maxRecords < 1 || maxBytes < 2048) throw new ArgumentOutOfRangeException();
        this.maxRecords = maxRecords; this.maxBytes = maxBytes;
        stream = new FileStream(Path.Combine(output, Filename), FileMode.CreateNew, FileAccess.Write, FileShare.Read);
    }
    JsonObject Envelope(string stage, JsonObject details) => new()
    {
        ["schema_version"] = "uios.probe-diagnostic/v0.10.1", ["sequence"] = records,
        ["elapsed_ms"] = clock.ElapsedMilliseconds, ["stage"] = stage, ["details"] = details,
        ["release_authoritative"] = false, ["machine_parity_passed"] = false, ["release_eligible"] = false
    };
    internal void Write(string stage, JsonObject details)
    {
        if (capped) return;
        var bytes = Canonical.Bytes(Envelope(stage, details));
        if (records >= maxRecords || stream.Length + bytes.Length > maxBytes - 1024)
        {
            capped = true;
            bytes = Canonical.Bytes(Envelope("diagnostics.truncated", new JsonObject { ["reason"] = "bounded diagnostic budget exhausted", ["max_records"] = maxRecords, ["max_bytes"] = maxBytes }));
        }
        stream.Write(bytes); stream.Flush(true); records++;
    }
    internal static JsonObject Error(Exception e) => new() { ["type"] = e.GetType().Name, ["message"] = e.Message.Length > 2048 ? e.Message[..2048] : e.Message, ["hresult"] = e.HResult };
    public void Dispose() => stream.Dispose();
}
