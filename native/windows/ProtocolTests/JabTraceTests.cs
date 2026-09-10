using System.Text.Json.Nodes;

internal static class JabTraceTests
{
    internal static JsonObject Request() => new() { ["schema_version"] = "uios.windows-probe-request/v0.14", ["provider"] = "jab",
        ["pid"] = 1, ["hwnd"] = 44L, ["samples"] = 1, ["jab_trace"] = new JsonObject { ["duration_ms"] = 1000 } };
    sealed class Fake : IJabTraceApi
    {
        internal long Clock = 1000000; internal int Releases, Callbacks, NullSetters; internal string Mode = "good"; internal Action? PumpFault, ContextFault, FocusFault, WindowFault;
        int windowReads;
        readonly Dictionary<string, Action<JabEvent>> subscribers = new();
        readonly Dictionary<(int, long), int> refs = new(); bool emitted;
        long Own(int vm, long c) { if (c != 0) refs[(vm, c)] = refs.GetValueOrDefault((vm, c)) + 1; return c; }
        internal bool ReleasedAll => refs.Values.All(v => v == 0);
        public int Root(nint h, out int vm, out long c) { vm = 7; c = Own(vm, 10); return Mode == "root-failure" ? 0 : 1; }
        public int Focus(nint h, out int vm, out long c)
        {
            vm = Mode == "foreign-focus" ? 8 : 7; c = Own(vm, 30);
            FocusFault?.Invoke();
            if (Mode == "slow-focus") Clock += 600;
            if (Mode == "focus-throw") throw new IOException("original fake JAB focus failure");
            return 1;
        }
        public long Top(int vm, long c) { if (Mode == "slow-top") Clock += 1100; return Own(vm, 20); }
        public nint Hwnd(int vm, long c) { if (++windowReads > 1) WindowFault?.Invoke(); return Mode == "wrong-hwnd" ? 45 : 44; }
        public int Same(int vm, long a, long b) => a == b ? 1 : 0;
        public int Context(int vm, long c, out JabReader.Context v)
        { v = new() { name = "node", roleEn = "text", statesEn = "focused", text = 1, x = 2, y = 3, width = 30, height = 20 }; ContextFault?.Invoke(); return Mode == "info-false" ? 0 : 1; }
        public int Text(int vm, long c, out JabReader.TextInfo v, int x, int y) { v = new() { charCount = 4, caretIndex = 2, indexAtPoint = 0 }; return 1; }
        public int Attributes(int vm, long c, int index, out JabReader.TextAttributes v)
        { v = new() { family = index == 0 ? "Example" : "Fallback report", size = 14, foreground = "#000000", background = "#ffffff" }; return Mode == "attrs-false" ? 0 : 1; }
        public int Rect(int vm, long c, out JabReader.TextRect v, int index)
        { v = new() { x = index * 7, y = 3, width = 7, height = 16 }; return Mode == "rect-false" ? 0 : 1; }
        public void Release(int vm, long c)
        { if (!refs.TryGetValue((vm, c), out int count) || count == 0) throw new IOException("wrong VM/reference release"); refs[(vm, c)]--; Releases++; }
        public void Subscribe(string kind, Action<JabEvent>? receive)
        { if (receive is null) { subscribers.Remove(kind); NullSetters++; } else subscribers.Add(kind, receive); }
        public void Pump()
        {
            if (emitted || Mode == "idle") return; emitted = true;
            if (Mode == "late-pump") { Clock += 1100; return; }
            foreach (var p in subscribers.ToArray())
            {
                int count = Mode == "overflow" ? 20 : 1;
                for (int i = 0; i < count; i++)
                {
                    int vm = Mode == "foreign-events" ? 8 : 7;
                    long e = Own(vm, 100 + Callbacks++), source = Own(vm, 30);
                    long a = p.Key == "active_descendent" ? Own(vm, 30) : 0, b = p.Key == "active_descendent" ? Own(vm, 30) : 0;
                    p.Value(new(p.Key, vm, e, source, a, b, 1, 2));
                }
            }
            PumpFault?.Invoke();
        }
    }
    internal static int Run(string parent)
    {
        int checks = 0;
        void Check(bool value, string reason) { if (!value) throw new Exception(reason); checks++; }
        var spec = Request(); Check(JabTracePolicy.Spec(spec) == 1000, "JAB duration");
        foreach (int bad in new[] { 999, 5001 })
        {
            var invalid = Request(); invalid["jab_trace"]!["duration_ms"] = bad;
            try { JabTracePolicy.Spec(invalid); throw new Exception("invalid trace duration accepted"); } catch (IOException) { checks++; }
        }
        Check(JabTracePolicy.References(new("active_descendent", 7, 30, 30, 30, 30)).Count() == 4, "equal reference acquisitions deduplicated");
        Check(JabTracePolicy.Utf16("\ud800") == "ANg=", "unpaired UTF-16 code unit changed");
        foreach (string mode in new[] { "good", "idle", "foreign-focus", "foreign-events", "info-false", "attrs-false", "rect-false", "root-failure", "wrong-hwnd", "focus-throw", "slow-top", "overflow", "late-pump", "slow-focus" })
        {
            string folder = Path.Combine(parent, "jab-trace-" + mode); Directory.CreateDirectory(folder);
            var fake = new Fake { Mode = mode }; bool failed = false;
            using var journal = new JabTraceJournal(folder, Request(), () => fake.Clock, 1000);
            try { new JabTraceSession(fake, journal, 44, () => { }, () => fake.Clock, ms => fake.Clock += ms).Run(1000); }
            catch (IOException) { failed = true; }
            var reference = journal.Seal();
            Check(fake.ReleasedAll, mode + ": acquired Java references leaked");
            var lines = File.ReadAllLines(Path.Combine(folder, JabTraceJournal.Filename)).Select(s => JsonNode.Parse(s)!.AsObject()).ToArray();
            var terminal = lines.Last()["data"]!.AsObject();
            Check(lines.Last()["kind"]!.GetValue<string>() == "terminal", mode + ": terminal missing");
            bool expectedFailure = mode is "root-failure" or "wrong-hwnd" or "focus-throw" or "slow-top" or "overflow" or "late-pump" or "slow-focus";
            Check(failed == expectedFailure && terminal["completed"]!.GetValue<bool>() == !expectedFailure, mode + ": failure boundary");
            Check(terminal["global_reference_cleanup_verified"]!.GetValue<bool>() == false, "upstream cleanup fabricated");
            Check(reference["sha256"]!.GetValue<string>() == Canonical.Sha(File.ReadAllBytes(Path.Combine(folder, JabTraceJournal.Filename))), "JAB journal hash");
            if (!expectedFailure)
            {
                Check(fake.NullSetters == 6, "all setters must be cleared");
                var samples = lines.Where(r => r["kind"]!.GetValue<string>() == "focus_sample").ToArray();
                Check(samples.Length >= 3, "focus samples missing");
                if (mode == "good") Check(samples[0]["data"]!["snapshot"]!["text_probe"]!["positions"]!.AsArray().Count == 2, "first/caret text probes missing");
                if (mode == "idle") Check(terminal["events"]!.GetValue<int>() == 0, "idle invented callbacks");
            }
            // Optional host-only fixture export for an independent Python parser
            // replay. Never opt in on the production probe or use as native data.
            string? export = Environment.GetEnvironmentVariable("UIOS_JAB_TEST_FIXTURE_OUTPUT");
            if (export is not null)
            {
                string dest = Path.Combine(export, mode); Directory.CreateDirectory(dest);
                File.Copy(Path.Combine(folder, JabTraceJournal.Filename), Path.Combine(dest, JabTraceJournal.Filename), false);
                Canonical.SaveNew(Path.Combine(dest, "request.json"), Request());
            }
        }
        foreach (string mode in new[] { "journal-closed", "journal-full", "full-in-context", "full-in-focus", "full-in-bind" })
        {
            string folder = Path.Combine(parent, "jab-trace-" + mode); Directory.CreateDirectory(folder);
            var fake = new Fake { Mode = mode == "full-in-focus" ? "idle" : "good" };
            var original = new IOException("original native " + mode + " failure before broken journal cleanup");
            using var journal = new JabTraceJournal(folder, Request(), () => fake.Clock, 1000);
            Action fault = () =>
            {
                if (mode == "journal-closed") journal.Dispose();
                else
                {
                    try { while (true) journal.Add("heartbeat", new()); }
                    catch (IOException x) when (x.Message.Contains("budget exhausted")) { }
                }
                throw original;
            };
            if (mode == "full-in-context") fake.ContextFault = fault;
            else if (mode == "full-in-focus") fake.FocusFault = fault;
            else if (mode == "full-in-bind") fake.WindowFault = fault;
            else fake.PumpFault = fault;
            Exception? seen = null;
            try { new JabTraceSession(fake, journal, 44, () => { }, () => fake.Clock, ms => fake.Clock += ms).Run(1000); }
            catch (Exception x) { seen = x; }
            Check(ReferenceEquals(seen, original), mode + ": cleanup overwrote original native failure");
            Check(fake.Callbacks == (mode == "full-in-focus" ? 0 : 6) && fake.ReleasedAll, mode + ": broken journal stranded delivered references");
            Check(fake.NullSetters == 6, mode + ": broken journal skipped native unregistration");
            var reference = journal.Seal();
            Check(reference["sha256"]!.GetValue<string>() == Canonical.Sha(File.ReadAllBytes(Path.Combine(folder, JabTraceJournal.Filename))), mode + ": failure journal seal differs");
            string? export = Environment.GetEnvironmentVariable("UIOS_JAB_TEST_FIXTURE_OUTPUT");
            if (export is not null)
            {
                string dest = Path.Combine(export, mode); Directory.CreateDirectory(dest);
                File.Copy(Path.Combine(folder, JabTraceJournal.Filename), Path.Combine(dest, JabTraceJournal.Filename), false);
                Canonical.SaveNew(Path.Combine(dest, "request.json"), Request());
            }
        }
        return checks;
    }
}
