using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json.Nodes;

internal sealed class PassiveEvents : IDisposable
{
    [UnmanagedFunctionPointer(CallingConvention.Winapi)]
    delegate void Callback(nint hook, uint ev, nint hwnd, int obj, int child, uint thread, uint time);
    [StructLayout(LayoutKind.Sequential)] struct Message
    { public nint hwnd; public uint message; public nuint wparam; public nint lparam; public uint time; public int x, y; public uint extra; }
    [DllImport("user32.dll", SetLastError = true)] static extern nint SetWinEventHook(uint min, uint max, nint dll, Callback fn, uint pid, uint thread, uint flags);
    [DllImport("user32.dll")] static extern bool UnhookWinEvent(nint hook);
    [DllImport("user32.dll")] static extern bool PeekMessageW(out Message msg, nint hwnd, uint min, uint max, uint remove);
    [DllImport("user32.dll")] static extern bool TranslateMessage(ref Message msg);
    [DllImport("user32.dll")] static extern nint DispatchMessageW(ref Message msg);
    readonly Thread worker;
    readonly ManualResetEventSlim ready = new(false);
    readonly EventJournal journal;
    readonly int pid, duration;
    readonly string outputPath, requestSha;
    volatile bool stop;
    string? error;
    long startQpc, elapsed;
    bool hooksRemoved;
    JsonObject? before, after;
    internal PassiveEvents(int productPid, int durationMs, string output, string boundRequestSha)
    {
        pid = productPid; duration = durationMs; journal = new(pid, duration);
        outputPath = Path.Combine(output, "events.json"); requestSha = boundRequestSha;
        worker = new Thread(Collect) { IsBackground = true, Name = "UIOS passive WinEvent observer" };
        worker.SetApartmentState(ApartmentState.MTA); worker.Start();
        if (!ready.Wait(2000)) { stop = true; throw new IOException("passive event hook startup timed out"); }
        if (error != null) { worker.Join(2000); throw new IOException(error); }
    }
    static JsonObject Foreground()
    {
        var hwnd = Desktop.GetForegroundWindow(); Desktop.GetWindowThreadProcessId(hwnd, out var owner);
        return new() { ["hwnd"] = hwnd.ToInt64(), ["pid"] = owner };
    }
    void Collect()
    {
        nint foreground = 0, focus = 0; GCHandle handle = default;
        var timer = new Stopwatch();
        Callback fn = (_, ev, hwnd, obj, child, thread, time) =>
        {
            try
            {
                Desktop.GetWindowThreadProcessId(hwnd, out var owner);
                journal.Add(ev, hwnd.ToInt64(), owner, obj, child, thread, time, timer.ElapsedMilliseconds);
            }
            catch (Exception e) { error ??= "native event callback failed: " + e.GetType().Name; }
        };
        try
        {
            handle = GCHandle.Alloc(fn);
            // Exact event IDs, OUTOFCONTEXT | SKIPOWNPROCESS. No injected DLL,
            // SendInput, SetFocus, UIA Invoke, or screen-reader automation.
            foreground = SetWinEventHook(3, 3, 0, fn, 0, 0, 2);
            focus = SetWinEventHook(0x8005, 0x8005, 0, fn, (uint)pid, 0, 2);
            if (foreground == 0 || focus == 0) throw new IOException("cannot register both passive WinEvent hooks");
            before = Foreground(); startQpc = Stopwatch.GetTimestamp(); timer.Start(); ready.Set();
            while (!stop && timer.ElapsedMilliseconds < duration && error == null && !journal.Overflow)
            {
                // Pump and unhook on the registering thread. Bound even a busy
                // queue; callbacks perform no COM/provider or text calls.
                for (int i = 0; i < 128 && timer.ElapsedMilliseconds < duration && !stop &&
                     PeekMessageW(out var msg, 0, 0, 0, 1); i++)
                { TranslateMessage(ref msg); DispatchMessageW(ref msg); }
                Thread.Sleep(5);
            }
            elapsed = timer.ElapsedMilliseconds; after = Foreground();
            if (journal.Overflow) error ??= "passive event record budget exceeded";
            if (stop && elapsed < duration) error ??= "passive event capture interrupted";
        }
        catch (Exception e) { error ??= "passive event acquisition failed: " + e.Message; }
        finally
        {
            bool fRemoved = focus != 0 && UnhookWinEvent(focus);
            bool gRemoved = foreground != 0 && UnhookWinEvent(foreground);
            hooksRemoved = fRemoved && gRemoved;
            if (focus != 0 && !fRemoved) error ??= "focus hook removal failed";
            if (foreground != 0 && !gRemoved) error ??= "foreground hook removal failed";
            if (handle.IsAllocated) handle.Free();
            try { Canonical.SaveNew(outputPath, Report()); }
            catch (Exception e) { error ??= "passive event output failed: " + e.Message; }
            ready.Set();
        }
    }
    internal JsonObject Finish()
    {
        if (!worker.Join(duration + 2000)) throw new IOException("passive event worker did not terminate");
        if (error != null) throw new IOException(error);
        return new() { ["path"] = "events.json", ["sha256"] = Canonical.Sha(File.ReadAllBytes(outputPath)) };
    }
    JsonObject Report() => new() {
            ["schema_version"] = "uios.windows-passive-events/v0.11", ["request_sha256"] = requestSha,
            ["product_pid"] = pid, ["requested_duration_ms"] = duration, ["measured_duration_ms"] = elapsed,
            ["started_at_qpc"] = startQpc, ["qpc_frequency"] = Stopwatch.Frequency,
            ["foreground_before"] = before, ["foreground_after"] = after,
            ["events"] = journal.Snapshot(), ["overflow"] = journal.Overflow, ["hooks_removed"] = hooksRemoved,
            ["status"] = error == null ? "observed" : "failed", ["error"] = error, ["input_injected"] = false,
            ["scope"] = "Global foreground PID/HWND only; product Win32 focus events. No semantic-node mapping, tray attribution, invoked-action/outcome, virtual JAB focus, AT speech/task, motion or traversal acceptance.",
            ["release_authoritative"] = false, ["machine_parity_passed"] = false, ["release_eligible"] = false
        };
    public void Dispose()
    {
        stop = true;
        // Do not mask the original capture exception with cleanup errors.
        if (worker.Join(2000)) ready.Dispose();
    }
}
