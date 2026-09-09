using System.Text.Json.Nodes;

internal static class ProbeIoSelfTest
{
    // Deliberately writes fixture.* stages, never a valid capture request or
    // observation.json. Can run without touching any app, desktop or UI API.
    internal static JsonObject Run(string root)
    {
        int checks = 0;
        void Check(bool value, string message) { if (!value) throw new IOException("I/O self-test: " + message); checks++; }
        string Folder(string name) { var p = Path.Combine(root, name); if (Directory.Exists(p)) throw new IOException("fixture output already exists"); Directory.CreateDirectory(p); return p; }
        string FixtureDigest(string p) => Canonical.Sha(File.ReadAllBytes(Path.Combine(p, ProbeDiagnostics.Filename)));
        var success = Folder("fixture-success");
        int successCode = ProbeRunner.Execute(success, log =>
        {
            log.Write("fixture.ready", new JsonObject { ["fixture"] = true });
            string digest = log.Seal();
            Check(log.IsClosed, "success hash was obtained before writer closed");
            using (var exclusive = new FileStream(Path.Combine(success, ProbeDiagnostics.Filename), FileMode.Open, FileAccess.Read, FileShare.None))
                Check(exclusive.Length > 0, "writer handle still prevents exclusive readback");
            Check(digest == FixtureDigest(success) && log.Seal() == digest, "success seal is not byte-bound/idempotent");
            bool rejected = false; try { log.Write("fixture.illegal_append", new JsonObject()); } catch (IOException) { rejected = true; }
            Check(rejected, "sealed journal accepted mutation");
        });
        Check(successCode == 0, "success path failed");
        var failure = Folder("fixture-failure");
        int failureCode = ProbeRunner.Execute(failure, log =>
        {
            log.Write("fixture.before_failure", new JsonObject());
            throw new IOException("fixture original capture failure");
        });
        var first = Canonical.Load(Path.Combine(failure, "error.json"));
        Check(failureCode == 1 && Canonical.Text(first["primary_error"]!.AsObject(), "message") == "fixture original capture failure", "original error was lost");
        Check(Canonical.Text(first, "diagnostics_sha256") == FixtureDigest(failure) && first["diagnostics_closed"]!.GetValue<bool>(), "failure readback did not close and hash the journal");
        Check(File.ReadAllText(Path.Combine(failure, ProbeDiagnostics.Filename)).Contains("fixture.before_failure"), "failure erased original diagnostic prefix");
        var late = Folder("fixture-after-seal-failure");
        int lateCode = ProbeRunner.Execute(late, log =>
        {
            log.Write("fixture.ready", new JsonObject()); log.Seal();
            throw new IOException("fixture terminal output failure");
        }, () => throw new IOException("fixture secondary context failure"));
        var lateResult = Canonical.Load(Path.Combine(late, "error.json"));
        Check(lateCode == 1 && Canonical.Text(lateResult["primary_error"]!.AsObject(), "message") == "fixture terminal output failure", "sealed diagnostic/context failure masked primary exception");
        Check(lateResult["secondary_errors"]!.AsArray().Count == 1 && Canonical.Text(lateResult, "diagnostics_sha256") == FixtureDigest(late), "secondary exception or sealed hash missing");
        var blocked = Folder("fixture-report-path-blocked"); Directory.CreateDirectory(Path.Combine(blocked, "error.json"));
        int blockedCode = ProbeRunner.Execute(blocked, log => { log.Write("fixture.before_failure", new JsonObject()); throw new IOException("fixture original preserved across report error"); });
        Check(blockedCode == 1 && Directory.Exists(Path.Combine(blocked, "error.json")), "report path conflict crashed or overwrote prior evidence");
        var fallback = Canonical.Load(Path.Combine(blocked, "error-reporting-failed.json"));
        Check(Canonical.Text(fallback["primary_error"]!.AsObject(), "message") == "fixture original preserved across report error", "fallback lost original error");
        foreach (var report in new[] { first, lateResult, fallback })
            Check(new[] { "release_authoritative", "machine_parity_passed", "release_eligible" }.All(k => report[k]!.GetValue<bool>() == false), "fixture claimed acceptance");
        return new JsonObject { ["schema_version"] = "uios.probe-io-self-test/v0.10.2", ["checks_passed"] = checks, ["filesystem_io_tested"] = true, ["windows_file_io_tested"] = OperatingSystem.IsWindows(), ["native_ui_tested"] = false, ["fixture_only"] = true, ["release_authoritative"] = false, ["machine_parity_passed"] = false, ["release_eligible"] = false };
    }
}
