using System.Diagnostics;
using System.Text.Json.Nodes;

// Passive native notifications plus explicitly sampled virtual focus. Neither
// callback receipt nor a Java accessibility attribute is an AT/paint verdict.
internal sealed class JabTraceSession
{
    readonly IJabTraceApi api; readonly JabTraceJournal journal; readonly nint hwnd;
    readonly Action checkTarget; readonly Func<long> now; readonly Action<int> sleep;
    readonly Queue<(int Sequence, JabEvent Event)> pending = new();
    readonly List<string> subscribed = new(); readonly object gate = new();
    readonly JsonArray cleanupErrors = new();
    int vm, eventCount, discardedVm, queries, callId, polls; long root, top, previousFocus;
    int previousVm; long lastPollStart, lastPollEnd; string? callbackError; readonly int ownerThread = Environment.CurrentManagedThreadId;
    internal JabTraceSession(IJabTraceApi api, JabTraceJournal journal, nint hwnd, Action checkTarget,
        Func<long>? now = null, Action<int>? sleep = null)
    { this.api = api; this.journal = journal; this.hwnd = hwnd; this.checkTarget = checkTarget; this.now = now ?? Stopwatch.GetTimestamp; this.sleep = sleep ?? Thread.Sleep; }

    long Call(string name, Func<long> call, bool cleanup = false, Action<long>? onStarted = null)
    {
        if (!cleanup && ++queries > JabTracePolicy.MaxQueries) throw new IOException("JAB query budget exhausted");
        int id = callId++; long start = now();
        // Cleanup still executes if the journal is full or broken.
        if (cleanup)
        {
            Exception? writeError = null;
            try { journal.Add("call_begin", new() { ["call_id"] = id, ["api"] = name, ["cleanup"] = true }); } catch (Exception e) { writeError = e; }
            long result = call();
            if (writeError is not null) throw writeError;
            journal.Add("call_end", new() { ["call_id"] = id, ["api"] = name, ["return_value"] = IsVoid(name) ? null : result }); return result;
        }
        long entered = journal.Add("call_begin", new() { ["call_id"] = id, ["api"] = name, ["cleanup"] = false });
        onStarted?.Invoke(entered);
        long value = call(); journal.Add("call_end", new() { ["call_id"] = id, ["api"] = name, ["return_value"] = IsVoid(name) ? null : value });
        if (now() - start > journal.Frequency) throw new IOException("JAB call exceeded 1000 ms soft limit: " + name);
        return value;
    }
    static bool IsVoid(string name) => name == "releaseJavaObject" || JabTracePolicy.Setters.Values.Contains(name);
    void Release(int owner, long c)
    {
        if (c != 0) Call("releaseJavaObject", () => { api.Release(owner, c); return 0; }, cleanup: true);
    }
    void ReleasePreserving(int owner, long c, Exception? primary)
    {
        try { Release(owner, c); }
        catch (Exception x) when (primary is not null) { cleanupErrors.Add(x.GetType().Name + ": " + x.Message); }
    }
    void ReleaseEvent(JabEvent e)
    {
        Exception? failure = null;
        foreach (long c in JabTracePolicy.References(e)) { try { Release(e.Vm, c); } catch (Exception x) { failure ??= x; } }
        if (failure is not null) throw failure;
    }
    void Receive(JabEvent e)
    {
        // Never unwind an exception into unmanaged callback dispatch. Querying
        // Java from here would be reentrant; copy scalar arguments and enqueue.
        bool queued = false;
        try
        {
            lock (gate)
            {
                if (Environment.CurrentManagedThreadId != ownerThread) callbackError ??= "unexpected JAB callback thread";
                if (eventCount >= JabTracePolicy.MaxEvents) callbackError ??= "JAB callback budget exhausted";
                else
                {
                    int index = eventCount++;
                    journal.Add("callback", new() { ["event_sequence"] = index, ["event_kind"] = e.Kind,
                        ["vm_id"] = e.Vm, ["event_jobject64_hex"] = JabTracePolicy.Hex(e.Event),
                        ["source_jobject64_hex"] = JabTracePolicy.Hex(e.Source), ["old_jobject64_hex"] = JabTracePolicy.Hex(e.Old),
                        ["new_jobject64_hex"] = JabTracePolicy.Hex(e.New), ["old_position"] = e.OldPosition,
                        ["new_position"] = e.NewPosition, ["callback_thread_id"] = Environment.CurrentManagedThreadId });
                    pending.Enqueue((index, e)); queued = true;
                }
            }
        }
        catch (Exception x) { callbackError ??= x.GetType().Name + ": " + x.Message; }
        finally
        {
            if (!queued) { try { ReleaseEvent(e); } catch (Exception x) { callbackError ??= x.Message; } }
        }
    }
    JsonObject Bind(int owner, long c)
    {
        var result = new JsonObject { ["vm_id"] = owner, ["context_jobject64_hex"] = JabTracePolicy.Hex(c),
            ["status"] = "unbound", ["hwnd"] = null, ["same_top_api_return"] = null };
        if (owner != vm || c == 0) { result["status"] = owner != vm ? "foreign_vm" : "null_context"; return result; }
        long acquired = 0; Exception? primary = null;
        try
        {
            Call("getTopLevelObject", () => acquired = api.Top(owner, c));
            if (acquired == 0) { result["status"] = "top_unavailable"; return result; }
            long found = Call("getHWNDFromAccessibleContext", () => api.Hwnd(owner, acquired).ToInt64());
            long same = Call("isSameObject", () => api.Same(owner, acquired, top));
            result["hwnd"] = found; result["same_top_api_return"] = same;
            result["status"] = found == hwnd.ToInt64() && same != 0 ? "bound" : "different_window_or_unavailable";
            return result;
        }
        catch (Exception x) { primary = x; throw; }
        finally { ReleasePreserving(owner, acquired, primary); }
    }
    JsonObject Snapshot(int owner, long c, bool text)
    {
        var binding = Bind(owner, c); var output = new JsonObject { ["binding"] = binding, ["atomic_snapshot"] = false };
        if (binding["status"]!.GetValue<string>() != "bound") return output;
        JabReader.Context n = default;
        long ok = Call("getAccessibleContextInfo", () => api.Context(owner, c, out n));
        output["context_api_return"] = ok;
        if (ok == 0) return output;
        output["context"] = new JsonObject { ["name"] = n.name, ["role_en_raw"] = n.roleEn, ["states_en_raw"] = n.statesEn,
            ["provider_value_validity"] = "not_independently_validated",
            ["accessible_text"] = n.text != 0, ["x"] = n.x, ["y"] = n.y, ["width"] = n.width, ["height"] = n.height,
            ["literal_fields_may_be_truncated"] = (n.name?.Length >= 1023 || n.roleEn?.Length >= 255 || n.statesEn?.Length >= 255) };
        if (!text || n.text == 0) return output;
        JabReader.TextInfo first = default;
        long got = Call("getAccessibleTextInfo", () => api.Text(owner, c, out first, n.x, n.y));
        var facts = new JsonObject { ["text_info_api_return"] = got, ["atomic_snapshot"] = false,
            ["physical_font_file_binding_verified"] = false, ["glyph_identity_verified"] = false,
            ["rendered_resource_binding_verified"] = false };
        output["text_probe"] = facts;
        if (got == 0) { facts["status"] = "failed"; return output; }
        facts["char_count"] = first.charCount; facts["caret_index"] = first.caretIndex; facts["index_at_point"] = first.indexAtPoint;
        if (!JabObservationPolicy.ValidTextInfo(first.charCount, first.caretIndex, first.indexAtPoint)) { facts["status"] = "invalid_text_info"; return output; }
        var probes = new JsonArray(); facts["positions"] = probes;
        // Two exact UTF-16 indices, not whole-run coverage or glyph indices.
        var indices = new List<int>(); if (first.charCount > 0) indices.Add(0);
        if (first.caretIndex > 0 && first.caretIndex < first.charCount) indices.Add(first.caretIndex);
        bool complete = true;
        foreach (int index in indices)
        {
            JabReader.TextAttributes a = default; JabReader.TextRect rect = default;
            long attr = Call("getAccessibleTextAttributes", () => api.Attributes(owner, c, index, out a));
            long rectOk = Call("getAccessibleTextRect", () => api.Rect(owner, c, out rect, index));
            var point = new JsonObject { ["utf16_index"] = index, ["index_basis"] = index == 0 ? "first_utf16_unit" : "observed_caret",
                ["attributes_api_return"] = attr, ["rect_api_return"] = rectOk };
            if (attr != 0) point["attributes"] = new JsonObject { ["source"] = "getAccessibleTextAttributes",
                ["font_family"] = a.family, ["font_family_utf16le_base64"] = JabTracePolicy.Utf16(a.family),
                ["font_size"] = a.size, ["foreground"] = a.foreground, ["background"] = a.background,
                ["provider_value_validity"] = "not_independently_validated; public BOOL may only prove IPC returned",
                ["bold_api_value"] = a.bold, ["italic_api_value"] = a.italic,
                ["family_may_be_truncated"] = a.family?.Length >= 255, ["physical_font_file_binding_verified"] = false };
            if (rectOk != 0) point["character_rect"] = new JsonObject { ["source"] = "getAccessibleTextRect", ["x"] = rect.x, ["y"] = rect.y,
                ["width"] = rect.width, ["height"] = rect.height,
                ["availability"] = rect.width < 0 || rect.height < 0 ? "unavailable_or_invalid_reported" : "reported",
                ["coordinate_space"] = "JAB provider screen coordinates; physical DPI mapping unqualified",
                ["glyph_ink_bounds_verified"] = false };
            complete &= attr != 0 && rectOk != 0 && rect.width >= 0 && rect.height >= 0; probes.Add(point);
        }
        JabReader.TextInfo after = default;
        long checkedInfo = Call("getAccessibleTextInfo", () => api.Text(owner, c, out after, n.x, n.y));
        facts["post_text_info_api_return"] = checkedInfo;
        facts["post_char_count"] = checkedInfo == 0 ? null : after.charCount;
        facts["post_caret_index"] = checkedInfo == 0 ? null : after.caretIndex;
        bool same = checkedInfo != 0 && first.charCount == after.charCount && first.caretIndex == after.caretIndex;
        facts["status"] = !same ? "changed_or_unavailable" : complete ? "reported_sample_only" : "partial";
        facts["text_content_stability_verified"] = false;
        return output;
    }
    void Poll(long windowStart, long deadline)
    {
        int owner = 0; long focused = 0; Exception? primary = null;
        try
        {
            if (now() >= deadline) throw new IOException("JAB focus sampling deadline reached");
            int focusCall = callId; long pollStart = 0;
            long got = Call("getAccessibleContextWithFocus", () => api.Focus(hwnd, out owner, out focused), onStarted: qpc => pollStart = qpc);
            string status = JabObservationPolicy.FocusStatus(true, (int)got, vm, owner, focused);
            var data = new JsonObject { ["poll_sequence"] = polls, ["focus_call_id"] = focusCall, ["api_return"] = got, ["status"] = status,
                ["vm_id"] = owner, ["context_jobject64_hex"] = JabTracePolicy.Hex(focused), ["is_same_previous_api_return"] = null };
            if (status == "observed")
            {
                if (previousFocus != 0 && previousVm == owner)
                    data["is_same_previous_api_return"] = Call("isSameObject", () => api.Same(owner, focused, previousFocus));
                data["snapshot"] = Snapshot(owner, focused, true);
            }
            long pollEnd = journal.Add("focus_sample", data);
            polls++;
            long previous = lastPollStart == 0 ? windowStart : lastPollStart;
            if (pollStart >= deadline || pollEnd > deadline ||
                (pollStart - previous) * 1000 > JabTracePolicy.MaxPollGapMs * journal.Frequency)
                throw new IOException("JAB sampled focus window coverage exceeded");
            lastPollStart = pollStart; lastPollEnd = pollEnd;
            long old = previousFocus; previousFocus = 0; Release(previousVm, old);
            if (status == "observed") { previousVm = owner; previousFocus = focused; focused = 0; }
        }
        catch (Exception x) { primary = x; throw; }
        finally { ReleasePreserving(owner, focused, primary); }
    }
    void Drain(bool observe)
    {
        Exception? failure = null;
        while (true)
        {
            (int Sequence, JabEvent Event) item;
            lock (gate) { if (pending.Count == 0) break; item = pending.Dequeue(); }
            var e = item.Event;
            Exception? itemFailure = null;
            try
            {
                var data = new JsonObject { ["event_sequence"] = item.Sequence, ["callback_time_state_verified"] = false };
                if (e.Vm != vm) { discardedVm++; data["status"] = "foreign_vm_not_queried"; }
                else if (!observe) data["status"] = "cleanup_only_not_queried";
                else
                {
                    data["status"] = "queried_after_callback"; data["source"] = Snapshot(e.Vm, e.Source, false);
                    if (e.Kind == "active_descendent")
                    { data["old_descendent"] = Snapshot(e.Vm, e.Old, false); data["new_descendent"] = Snapshot(e.Vm, e.New, false); }
                }
                journal.Add("event_observation", data);
            }
            catch (Exception x) { itemFailure = x; }
            try { ReleaseEvent(e); }
            catch (Exception x)
            {
                if (itemFailure is not null) cleanupErrors.Add(x.GetType().Name + ": " + x.Message);
                else itemFailure = x;
            }
            if (observe && itemFailure is not null) throw itemFailure;
            // A broken journal must not strand the rest of the delivered queue.
            failure ??= itemFailure;
        }
        if (failure is not null) throw failure;
    }
    internal void Run(int durationMs)
    {
        Exception? primary = null; bool windowCompleted = false;
        void Cleanup(Action action) { try { action(); } catch (Exception x) { cleanupErrors.Add(x.GetType().Name + ": " + x.Message); } }
        try
        {
            checkTarget(); long got = Call("getAccessibleContextFromHWND", () => api.Root(hwnd, out vm, out root));
            if (got == 0 || root == 0) throw new IOException("JAB root unavailable");
            Call("getTopLevelObject", () => top = api.Top(vm, root));
            if (top == 0 || Call("getHWNDFromAccessibleContext", () => api.Hwnd(vm, top).ToInt64()) != hwnd.ToInt64())
                throw new IOException("JAB target top-level HWND unavailable or different");
            journal.Add("target", new() { ["vm_id"] = vm, ["hwnd"] = hwnd.ToInt64(), ["owner_thread_id"] = ownerThread,
                ["root_jobject64_hex"] = JabTracePolicy.Hex(root), ["top_jobject64_hex"] = JabTracePolicy.Hex(top) });
            foreach (var kind in JabTracePolicy.Setters.Keys)
            {
                // Register for cleanup BEFORE entering a setter that may fail.
                subscribed.Add(kind); Call(JabTracePolicy.Setters[kind], () => { api.Subscribe(kind, Receive); return 0; });
            }
            journal.Add("callbacks_registered", new() { ["setters_returned"] = new JsonArray(subscribed.Select(s => JsonValue.Create(JabTracePolicy.Setters[s])).ToArray()), ["provider_acknowledged"] = false });
            long start = journal.Add("window_start", new()), nextPoll = start;
            long deadline = start + (durationMs * journal.Frequency + 999) / 1000;
            while ((now() - start) * 1000 / journal.Frequency < durationMs)
            {
                checkTarget(); api.Pump();
                if (callbackError is not null) throw new IOException(callbackError);
                if (now() >= deadline) break;
                Drain(true);
                // Pump/provider work can consume the whole remaining window.
                if (now() >= deadline) break;
                if (now() >= nextPoll) { Poll(start, deadline); nextPoll = now() + (journal.Frequency * JabTracePolicy.PollMs + 999) / 1000; }
                journal.Add("heartbeat", new()); sleep(10);
            }
            checkTarget(); journal.Add("window_end", new());
            if ((now() - start) * 1000 / journal.Frequency > durationMs + 1500) throw new IOException("JAB window exceeded finalization grace");
            if (lastPollStart == 0 || (deadline - lastPollStart) * 1000 > JabTracePolicy.MaxPollGapMs * journal.Frequency || lastPollEnd > deadline)
                throw new IOException("JAB sampled focus window coverage incomplete");
            windowCompleted = true;
        }
        catch (Exception x) { primary = x; }
        finally
        {
            // There is no public cross-JVM unsubscribe/drain ACK. Keep receive
            // delegates active briefly in release-only mode before setter(NULL).
            // This limits retained delivered refs; it does NOT prove the upstream
            // queue empty or prevent a late native package being dropped by JAB.
            Cleanup(() => journal.Add("pre_unsubscribe_drain_begin", new()));
            for (int i = 0; i < 10; i++) { Cleanup(api.Pump); Cleanup(() => Drain(false)); Cleanup(() => sleep(10)); }
            Cleanup(() => journal.Add("pre_unsubscribe_drain_end", new() { ["upstream_queue_drained_verified"] = false }));
            foreach (var kind in subscribed.AsEnumerable().Reverse()) Cleanup(() => Call(JabTracePolicy.Setters[kind], () => { api.Subscribe(kind, null); return 0; }, cleanup: true));
            Cleanup(() => Drain(false));
            Cleanup(() => Release(previousVm, previousFocus)); Cleanup(() => Release(vm, top)); Cleanup(() => Release(vm, root));
            if (callbackError is not null) primary ??= new IOException(callbackError);
            bool complete = primary is null && cleanupErrors.Count == 0 && windowCompleted;
            Cleanup(() => journal.Add("terminal", new() { ["completed"] = complete, ["window_completed"] = windowCompleted,
                ["primary_error"] = primary is null ? null : ProbeDiagnostics.Error(primary), ["cleanup_errors"] = cleanupErrors.DeepClone(),
                ["events"] = eventCount, ["foreign_vm_events"] = discardedVm, ["focus_samples"] = polls, ["query_calls"] = queries,
                ["unregistration_calls_returned"] = cleanupErrors.Count == 0, ["all_callback_delivery_verified"] = false,
                ["upstream_queue_drained_verified"] = false, ["global_reference_cleanup_verified"] = false,
                ["at_task_passed"] = false, ["product_paint_verified"] = false }));
            if (primary is not null) System.Runtime.ExceptionServices.ExceptionDispatchInfo.Capture(primary).Throw();
            if (cleanupErrors.Count > 0) throw new IOException("JAB trace cleanup failed");
        }
    }
}
