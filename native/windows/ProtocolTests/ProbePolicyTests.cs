using System.Text.Json.Nodes;

internal static class ProbePolicyTests
{
    internal static int Run(string folder)
    {
        int checks = 0;
        void Check(bool condition, string message) { if (!condition) throw new Exception(message); checks++; }
        void Reject(Action action, string message)
        {
            bool rejected = false; try { action(); } catch (IOException) { rejected = true; }
            Check(rejected, message);
        }
        JsonObject Discovery(params uint[] ids) => new() { ["owner_hwnd"] = null, ["uid"] = null, ["guid"] = null, ["name"] = "Fixture", ["discovery_uids"] = new JsonArray(ids.Select(v => JsonValue.Create(v)).ToArray()) };
        var nineteen = Enumerable.Range(1, 19).Select(v => (long)v).ToArray();
        var pairs = TrayPolicy.DiscoveryPairs(nineteen, TrayPolicy.DiscoveryIds(Discovery(1000)));
        Check(pairs.Length == 19 && pairs.Last() == (19L, 1000U), "19 JVM windows and explicit UID 1000 must remain discoverable");
        var defaults = Discovery(); defaults.Remove("discovery_uids");
        Check(TrayPolicy.DiscoveryIds(defaults).SequenceEqual(Enumerable.Range(0, 32).Select(v => (uint)v)), "do not guess framework UID 1000");
        Reject(() => TrayPolicy.DiscoveryPairs(Enumerable.Range(1, 129).Select(v => (long)v), new uint[] { 1000 }), "window budget bypass");
        Reject(() => TrayPolicy.DiscoveryIds(Discovery(1000, 1000)), "duplicate hints accepted");
        Reject(() => TrayPolicy.DiscoveryIds(Discovery()), "empty explicit hints accepted");
        Reject(() => TrayPolicy.DiscoveryIds(Discovery(Enumerable.Range(1, 33).Select(v => (uint)v).ToArray())), "UID budget bypass");
        var explicitId = Discovery(1000); explicitId["owner_hwnd"] = 42;
        Reject(() => TrayPolicy.DiscoveryIds(explicitId), "explicit and discovery modes mixed");
        var icon = new TrayPolicy.Box(100, 100, 116, 116); var hit = new TrayPolicy.Box(96, 96, 120, 120);
        List<string> Reasons(string name = "Fixture", bool button = true, bool offscreen = false, int pid = 64, int? session = 1, TrayPolicy.Box? bounds = null) => TrayPolicy.BaseRejections("Fixture", name, button, offscreen, pid, session, 64, 1, bounds ?? hit, icon);
        Check(Reasons().Count == 0, "exact fixture identity rejected");
        Check(Reasons(name: "fixture").Contains("name_not_exact"), "case folded name accepted");
        Check(Reasons(name: " Fixture").SequenceEqual(new[] { "name_not_exact" }), "leading U+0020 was trimmed");
        Check(TrayPolicy.BaseRejections(" Fixture", " Fixture", true, false, 64, 1, 64, 1, hit, icon).Count == 0, "literal observed name cannot be bound exactly");
        Check(Reasons(button: false).Contains("control_type_not_button"), "Pane substituted for Button");
        Check(Reasons(offscreen: true).Contains("offscreen"), "offscreen identity accepted");
        Check(Reasons(pid: 65).Contains("uia_pid_not_actual_shell"), "same-name non-shell accepted");
        Check(Reasons(session: 2).Contains("uia_session_mismatch"), "other session accepted");
        Check(Reasons(session: null).Contains("uia_session_unavailable"), "unknown session accepted");
        Check(Reasons(bounds: new TrayPolicy.Box(101, 100, 120, 120)).Contains("uia_rectangle_does_not_contain_native_icon"), "overlap substituted for full containment");
        Check(Reasons(bounds: new TrayPolicy.Box(double.NaN, 100, 120, 120)).Contains("uia_rectangle_nonfinite_or_empty"), "nonfinite native geometry accepted");
        Check(TrayPolicy.HostRejections(42, 64, 1, 64, 1, true).Count == 0, "matching native ancestor rejected");
        Check(TrayPolicy.HostRejections(0, null, null, 64, 1, false).Count == 4, "unknown ancestor fields must each be explained");
        Check(TrayPolicy.HostRejections(42, 65, 2, 64, 1, true).Count == 2, "wrong native ancestor owner/session accepted");
        TrayPolicy.RequireUnique(1, true); checks++;
        Reject(() => TrayPolicy.RequireUnique(0, true), "zero exact hits accepted");
        Reject(() => TrayPolicy.RequireUnique(2, true), "duplicate exact hits accepted");
        Reject(() => TrayPolicy.RequireUnique(1, false), "early match in incomplete search accepted");
        var diagnosticFolder = Path.Combine(folder, "diagnostics"); Directory.CreateDirectory(diagnosticFolder);
        using (var log = new ProbeDiagnostics(diagnosticFolder, maxRecords: 2))
        {
            log.Write("request.bound", new JsonObject { ["request_sha256"] = new string('a', 64) });
            log.Write("uia.candidate", new JsonObject { ["name"] = "Fixture", ["rejection_reasons"] = new JsonArray("name_not_exact") });
            log.Write("uia.search_result", new JsonObject()); log.Write("ignored_after_cap", new JsonObject());
        }
        var path = Path.Combine(diagnosticFolder, ProbeDiagnostics.Filename);
        var lines = File.ReadAllLines(path).Select(v => JsonNode.Parse(v)!.AsObject()).ToArray();
        Check(lines.Length == 3 && Canonical.Text(lines[2], "stage") == "diagnostics.truncated", "bounded logger must preserve prefix and append one truncation marker");
        Check(lines.Select((v, i) => v["sequence"]!.GetValue<int>() == i && v["release_authoritative"]!.GetValue<bool>() == false && v["release_eligible"]!.GetValue<bool>() == false).All(v => v), "diagnostic order/release status changed");
        Reject(() => { using var other = new ProbeDiagnostics(diagnosticFolder); }, "diagnostic file overwritten");
        var bytesFolder = Path.Combine(folder, "diagnostic-bytes"); Directory.CreateDirectory(bytesFolder);
        using (var log = new ProbeDiagnostics(bytesFolder, maxBytes: 2048)) log.Write("oversized", new JsonObject { ["name"] = new string('x', 4096) });
        var bytes = File.ReadAllBytes(Path.Combine(bytesFolder, ProbeDiagnostics.Filename));
        Check(bytes.Length < 2048 && Canonical.Text(JsonNode.Parse(bytes)!.AsObject(), "stage") == "diagnostics.truncated", "diagnostic byte cap bypass");
        return checks;
    }
}
