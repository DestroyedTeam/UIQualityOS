using System.Diagnostics;
using System.Text.Json.Nodes;

internal sealed class ProbeDiagnostics : IDisposable
{
    internal const string Filename = "diagnostics.jsonl";
    readonly FileStream stream;
    readonly string path;
    readonly Stopwatch clock = Stopwatch.StartNew();
    readonly int maxRecords, maxBytes;
    int records;
    bool capped;
    bool closed;
    string? sealedSha;
    internal bool IsClosed => closed;
    internal ProbeDiagnostics(string output, int maxRecords = 768, int maxBytes = 4 * 1024 * 1024)
    {
        if (maxRecords < 1 || maxBytes < 2048) throw new ArgumentOutOfRangeException();
        this.maxRecords = maxRecords; this.maxBytes = maxBytes;
        path = Path.Combine(output, Filename);
        stream = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.Read);
    }
    JsonObject Envelope(string stage, JsonObject details) => new()
    {
        ["schema_version"] = "uios.probe-diagnostic/v0.10.1", ["sequence"] = records,
        ["elapsed_ms"] = clock.ElapsedMilliseconds, ["stage"] = stage, ["details"] = details,
        ["release_authoritative"] = false, ["machine_parity_passed"] = false, ["release_eligible"] = false
    };
    internal void Write(string stage, JsonObject details)
    {
        if (closed) throw new IOException("diagnostic journal is closed; immutable tail cannot be extended");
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
    internal string Seal()
    {
        // Windows sharing is checked in both directions: a new File.ReadAllBytes
        // reader (FileShare.Read) conflicts with the existing write handle.
        // Flush and CLOSE before hashing on success and failure, never broaden
        // sharing or reopen the journal for mutation after this boundary.
        if (!closed)
        {
            try { stream.Flush(true); }
            finally { Dispose(); }
        }
        return sealedSha ??= Canonical.Sha(File.ReadAllBytes(path));
    }
    public void Dispose()
    {
        if (closed) return;
        try { stream.Dispose(); } finally { closed = true; }
    }
}
