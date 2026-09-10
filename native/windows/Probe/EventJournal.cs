using System.Text.Json.Nodes;

// Pure bounded record policy, shared with cross-platform protocol tests.
// A WinEvent is not an invoked action, a Java semantic node, or an AT result.
internal sealed class EventJournal
{
    internal const int MaxEvents = 1024;
    readonly int pid;
    readonly JsonArray events = new();
    internal bool Overflow { get; private set; }
    internal EventJournal(int productPid, int durationMs)
    {
        if (productPid <= 0 || durationMs < 1000 || durationMs > 10000)
            throw new IOException("passive event capture requires PID and 1000-10000 ms budget");
        pid = productPid;
    }
    internal void Add(uint kind, long hwnd, uint ownerPid, int objectId, int childId,
        uint eventThread, uint nativeTime, long callbackMs)
    {
        if (kind != 3 && kind != 0x8005) throw new IOException("unrequested native event");
        if (callbackMs < 0) throw new IOException("invalid monotonic callback time");
        // Focus subscription is product-scoped. Do not attribute Explorer focus
        // to a notification item or map an HWND to a Compose virtual component.
        if (kind == 0x8005 && ownerPid != pid) return;
        if (events.Count >= MaxEvents) { Overflow = true; return; }
        events.Add(new JsonObject {
            ["sequence"] = events.Count, ["event_id"] = kind,
            ["kind"] = kind == 3 ? "foreground" : "product_focus",
            ["hwnd"] = hwnd, ["owner_pid"] = ownerPid,
            ["object_id"] = objectId, ["child_id"] = childId,
            ["event_thread_id"] = eventThread, ["native_event_time_ms_uint32"] = nativeTime,
            ["callback_elapsed_ms"] = callbackMs
        });
    }
    internal JsonArray Snapshot() => (JsonArray)events.DeepClone();
}
