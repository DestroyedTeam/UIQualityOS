using System.Diagnostics;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text.Json.Nodes;

internal static class Program
{
    // WinExe intentionally creates no console and never foregrounds a window.
    // No launch, input injection, clipboard write, registry write or elevation.
    static int Main(string[] args)
    {
        try { return Run(args); }
        catch { return 2; } // Bad paths/initialization cannot become an unhandled CLR crash.
    }
    static int Run(string[] args)
    {
        bool ioTest = args.Length == 3 && args[0] == "--self-test-io" && args[1] == "--output";
        if (!ioTest && (args.Length != 4 || args[0] != "--request" || args[2] != "--output")) return 2;
        var output = Path.GetFullPath(args[^1]); if (Directory.Exists(output) || File.Exists(output)) return 2;
        Directory.CreateDirectory(output);
        using var watchdog = new Timer(_ =>
        {
            try { Canonical.SaveNew(Path.Combine(output, "timeout.json"), new JsonObject { ["status"] = "timeout", ["diagnostics_path"] = ProbeDiagnostics.Filename, ["diagnostics_may_be_partial"] = true, ["release_authoritative"] = false, ["machine_parity_passed"] = false, ["release_eligible"] = false }); }
            catch { } finally { Environment.Exit(124); }
        }, null, 30000, Timeout.Infinite);
        string? requestSha = null;
        return ProbeRunner.Execute(output, diagnostics =>
        {
            if (ioTest)
            {
                diagnostics.Write("fixture.self_test.begin", new JsonObject { ["fixture_only"] = true });
                var result = ProbeIoSelfTest.Run(output); result["diagnostics_sha256"] = diagnostics.Seal();
                Canonical.SaveNew(Path.Combine(output, "self-test.json"), result); return;
            }
            var request = Canonical.Load(args[1]); requestSha = Canonical.Sha(Canonical.Bytes(request));
            diagnostics.Write("request.bound", new JsonObject { ["request_sha256"] = requestSha, ["run_id"] = request["run_id"]?.DeepClone(), ["cell_id"] = request["cell_id"]?.DeepClone(), ["pid"] = request["pid"]?.DeepClone(), ["hwnd"] = request["hwnd"]?.DeepClone(), ["provider"] = request["provider"]?.DeepClone() });
            Capture(request, output, diagnostics);
        }, () => new JsonObject { ["request_sha256"] = requestSha, ["foreground_hwnd"] = OperatingSystem.IsWindows() ? Desktop.GetForegroundWindow().ToInt64() : null });
    }
    internal static string SafeFile(string root, string rel)
    {
        if (Path.IsPathRooted(rel) || rel.Contains(':') || rel.Contains('\\') || rel.Split('/').Any(p => p is "" or "." or "..")) throw new IOException("unsafe build-relative file path");
        string path = Path.Combine(root, rel); var current = new FileInfo(path).Directory;
        while (current != null && current.FullName.StartsWith(root, StringComparison.OrdinalIgnoreCase)) { if ((current.Attributes & FileAttributes.ReparsePoint) != 0) throw new IOException("build contains reparse directory"); current = current.Parent; }
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0) throw new IOException("build contains reparse file"); return path;
    }
    static void Capture(JsonObject request, string output, ProbeDiagnostics diagnostics)
    {
        if (!OperatingSystem.IsWindows() || !Environment.UserInteractive) throw new IOException("real interactive Windows required");
        using var me = WindowsIdentity.GetCurrent(); if (new WindowsPrincipal(me).IsInRole(WindowsBuiltInRole.Administrator)) throw new IOException("read-only probe must run as normal user, not elevated owner");
        bool jabTraceRequest = Canonical.Text(request, "schema_version") == "uios.windows-probe-request/v0.14";
        bool presentationRequest = Canonical.Text(request, "schema_version") == "uios.windows-probe-request/v0.13";
        bool motionRequest = Canonical.Text(request, "schema_version") == "uios.windows-probe-request/v0.12";
        bool eventRequest = Canonical.Text(request, "schema_version") == "uios.windows-probe-request/v0.11" || motionRequest || presentationRequest;
        var keys = new List<string> { "schema_version", "run_id", "cell_id", "target", "candidate_sha256", "contract_sha256", "implementation_plan_sha256", "nonce", "build_path", "executable_relative_path", "expected_files", "expected_file_set_sha256", "pid", "hwnd", "provider", "bridge_relative_path", "tray_identifier", "font_files", "samples", "interval_ms", "selectors", "selector_binding_sha256" };
        if (eventRequest) keys.Add("event_duration_ms");
        if (motionRequest) keys.Add("motion_capture");
        if (presentationRequest) keys.Add("presentation_capture");
        if (jabTraceRequest) keys.Add("jab_trace");
        Canonical.Keys(request, keys.ToArray());
        if ((!eventRequest && !jabTraceRequest && Canonical.Text(request, "schema_version") != "uios.windows-probe-request/v0.10") || Canonical.Text(request, "target") != "windows") throw new IOException("unknown probe request");
        if (jabTraceRequest) JabTracePolicy.Spec(request);
        int eventDuration = eventRequest && request["event_duration_ms"] != null ? request["event_duration_ms"]!.GetValue<int>() : 0;
        if (eventRequest && !((motionRequest || presentationRequest) && request["event_duration_ms"] == null) && (eventDuration < 1000 || eventDuration > 10000)) throw new IOException("passive event budget must be 1000-10000 ms");
        if (presentationRequest) PresentationPolicy.Spec(request);
        if (motionRequest)
        {
            var spec = request["motion_capture"]!.AsObject(); Canonical.Keys(spec, "target_fps", "duration_ms");
            MotionPolicy.FrameBudget(spec["target_fps"]!.GetValue<int>(), spec["duration_ms"]!.GetValue<int>());
            if (request["samples"]!.GetValue<int>() != 1) throw new IOException("dense motion capture needs one separate semantic snapshot");
        }
        foreach (var field in new[] { "contract_sha256", "implementation_plan_sha256", "nonce", "expected_file_set_sha256", "selector_binding_sha256" }) Canonical.Hash(Canonical.Text(request, field));
        if (request["candidate_sha256"] != null) Canonical.Hash(Canonical.Text(request, "candidate_sha256"));
        if (Canonical.Sha(Canonical.Bytes(request["selectors"]!)) != Canonical.Text(request, "selector_binding_sha256")) throw new IOException("selector map changed");
        var provider = Canonical.Text(request, "provider"); if (provider is not ("uia" or "jab" or "tray")) throw new IOException("unsupported provider");
        int samples = request["samples"]!.GetValue<int>(), interval = request["interval_ms"]!.GetValue<int>(); if (samples < 1 || samples > 20 || interval < 100 || interval > 1000 || samples * interval > 10000) throw new IOException("sampling budget exceeded");
        var root = Path.GetFullPath(Canonical.Text(request, "build_path")); var files = request["expected_files"]!.AsArray(); var handles = new List<FileStream>();
        if (files.Count < 1 || files.Count > 100000 || Canonical.Sha(Canonical.Bytes(files)) != Canonical.Text(request, "expected_file_set_sha256")) throw new IOException("invalid expected file set");
        var measured = new JsonArray(); var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        try
        {
            foreach (var item in files)
            {
                var entry = item!.AsObject(); Canonical.Keys(entry, "path", "sha256", "size_bytes"); var rel = Canonical.Text(entry, "path"); if (!names.Add(rel)) throw new IOException("duplicate/case-alias file path");
                var f = new FileStream(SafeFile(root, rel), FileMode.Open, FileAccess.Read, FileShare.Read); handles.Add(f);
                var actual = new JsonObject { ["path"] = rel, ["sha256"] = Convert.ToHexString(SHA256.HashData(f)).ToLowerInvariant(), ["size_bytes"] = f.Length };
                if (!JsonNode.DeepEquals(actual, entry)) throw new IOException("current package file bytes differ: " + rel); measured.Add(actual);
            }
            var diskNames = PackageFiles.List(root);
            if (!names.SetEquals(diskNames)) throw new IOException("package has unlisted/missing files");
            using var process = Process.GetProcessById(request["pid"]!.GetValue<int>()); var before = Desktop.ProcessIdentity(process);
            if (!string.Equals(Canonical.Text(before, "executable_path"), SafeFile(root, Canonical.Text(request, "executable_relative_path")), StringComparison.OrdinalIgnoreCase)) throw new IOException("PID does not run measured package executable");
            Desktop.Initialize(); Desktop.CheckDesktop(); var hwnd = new nint(request["hwnd"]!.GetValue<long>());
            diagnostics.Write("process.bound", new JsonObject { ["process"] = before.DeepClone(), ["foreground_hwnd"] = Desktop.GetForegroundWindow().ToInt64(), ["measured_file_set_sha256"] = Canonical.Sha(Canonical.Bytes(measured)) });
            using var events = eventDuration != 0 ? new PassiveEvents(process.Id, eventDuration, output, Canonical.Sha(Canonical.Bytes(request))) : null;
            if (events != null) diagnostics.Write("events.started", new JsonObject { ["duration_ms"] = eventDuration, ["input_injected"] = false });
            string? bridge = request["bridge_relative_path"]?.GetValue<string>();
            if (bridge != null && !names.Contains(bridge)) throw new IOException("JAB DLL must belong to the measured build set");
            if (jabTraceRequest)
            {
                using var journal = new JabTraceJournal(output, request);
                journal.Add("load_begin", new());
                using (var traceReader = new JabReader(SafeFile(root, bridge ?? throw new IOException("packaged bridge path required"))))
                {
                    journal.Add("load_end", new());
                    var session = new JabTraceSession(traceReader.TraceApi(), journal, hwnd, () =>
                    {
                        Desktop.CheckDesktop(); Desktop.CheckJabWindow(hwnd, process.Id);
                        if (!JsonNode.DeepEquals(before, Desktop.ProcessIdentity(process))) throw new IOException("JAB trace process identity changed");
                    });
                    session.Run(JabTracePolicy.Spec(request));
                }
                Desktop.CheckDesktop(); Desktop.CheckJabWindow(hwnd, process.Id);
                if (!JsonNode.DeepEquals(before, Desktop.ProcessIdentity(process))) throw new IOException("JAB trace process identity changed before finalization");
                var reference = journal.Seal();
                diagnostics.Write("capture.ready", new JsonObject { ["frames"] = 0, ["capture_kind"] = "jab_trace_no_pixels" });
                Canonical.SaveNew(Path.Combine(output, "observation.json"), new JsonObject
                {
                    ["schema_version"] = "uios.windows-probe-observation/v0.14", ["capture_kind"] = "jab_trace_no_pixels",
                    ["request"] = request.DeepClone(), ["request_sha256"] = Canonical.Sha(Canonical.Bytes(request)),
                    ["captured_at"] = DateTimeOffset.UtcNow.ToString("yyyy-MM-dd'T'HH:mm:ss'Z'"),
                    ["observer_executable_sha256"] = Canonical.Sha(File.ReadAllBytes(Environment.ProcessPath!)),
                    ["observer_assembly_sha256"] = Canonical.Sha(File.ReadAllBytes(typeof(Program).Assembly.Location)),
                    ["process"] = before, ["measured_file_set_sha256"] = Canonical.Sha(Canonical.Bytes(measured)),
                    ["frames"] = new JsonArray(), ["font_inventory"] = new JsonArray(), ["jab_trace"] = reference,
                    ["bridge_file"] = measured.First(v => Canonical.Text(v!.AsObject(), "path") == bridge)!.DeepClone(),
                    ["acquisition"] = "standalone passive JAB callbacks and sampled virtual-focus/text attributes; no GDI/DXGI/input/AT speech",
                    ["process_binding_scope"] = "live PID/start-time/executable path and read-locked disk package; loaded memory/resources are not attested",
                    ["diagnostics_path"] = ProbeDiagnostics.Filename, ["diagnostics_sha256"] = diagnostics.Seal(),
                    ["release_authoritative"] = false, ["machine_parity_passed"] = false, ["release_eligible"] = false
                });
                return;
            }
            using var jab = provider == "jab" ? new JabReader(SafeFile(root, bridge ?? throw new IOException("packaged bridge path required"))) : null;
            var frames = new JsonArray(); var timer = Stopwatch.StartNew();
            nint motionHost = 0; Desktop.Rect motionBounds = default; Func<Desktop.Rect>? motionRemeasure = null;
            for (int i = 0; i < samples; i++)
            {
                nint host = hwnd; Desktop.Rect bounds; JsonObject tree; Func<Desktop.Rect> remeasure;
                if (provider == "tray")
                {
                    var id = request["tray_identifier"]!.AsObject(); var discoveryIds = TrayPolicy.DiscoveryIds(id);
                    nint owner; uint uid;
                    if (id["owner_hwnd"] == null && id["uid"] == null && id["guid"] == null)
                    {
                        var found = new List<(nint Owner, uint Id, Desktop.Rect Bounds, JsonObject Tree, nint Host)>();
                        foreach (var registration in Desktop.DiscoverTray(process.Id, discoveryIds, diagnostics))
                        {
                            try { var match = UiaReader.Tray(Canonical.Text(id, "name"), registration.Bounds, diagnostics); found.Add((registration.Owner, registration.Id, registration.Bounds, match.Item1, match.Item2)); }
                            catch (TrayMatchException e) when (e.Complete && e.Matches == 0) { diagnostics.Write("tray.registration_rejected", new JsonObject { ["owner_hwnd"] = registration.Owner.ToInt64(), ["uid"] = registration.Id, ["reason"] = "completed UIA search found no exact identity match" }); }
                        }
                        TrayPolicy.RequireUnique(found.Count, true);
                        (owner, uid, bounds, tree, host) = found[0];
                    }
                    else { owner = new nint(id["owner_hwnd"]!.GetValue<long>()); uid = id["uid"]!.GetValue<uint>(); bounds = Desktop.Tray(owner, uid, id["guid"] == null ? Guid.Empty : Guid.Parse(Canonical.Text(id, "guid")), process.Id, diagnostics); (tree, host) = UiaReader.Tray(Canonical.Text(id, "name"), bounds, diagnostics); }
                    Desktop.ClearRectangle(host, bounds);
                    tree["notification_owner_hwnd"] = owner.ToInt64(); tree["notification_uid"] = uid; tree["notification_guid"] = id["guid"]?.DeepClone();
                    remeasure = () => Desktop.Tray(owner, uid, id["guid"] == null ? Guid.Empty : Guid.Parse(Canonical.Text(id, "guid")), process.Id, diagnostics);
                    // Same native ownership/rectangle checks, without durable
                    // per-frame journal writes. Two rechecks * two records *
                    // 301 frames would exhaust the bounded diagnostic journal.
                    motionRemeasure = () => Desktop.Tray(owner, uid, id["guid"] == null ? Guid.Empty : Guid.Parse(Canonical.Text(id, "guid")), process.Id);
                }
                else { bounds = Desktop.Window(hwnd, process.Id); tree = provider == "jab" ? jab!.Read(hwnd) : UiaReader.Read(hwnd); remeasure = () => Desktop.Window(hwnd, process.Id); motionRemeasure = remeasure; }
                motionHost = host; motionBounds = bounds;
                if (!bounds.Same(remeasure())) throw new IOException("window/icon rectangle changed while reading semantics");
                Desktop.ClearRectangle(host, bounds); var frame = Desktop.Pixels(bounds); Desktop.ClearRectangle(host, bounds);
                if (!bounds.Same(remeasure())) throw new IOException("window/icon rectangle changed while sampling pixels");
                if (Canonical.Sha(Canonical.Bytes(Desktop.ProcessIdentity(process))) != Canonical.Sha(Canonical.Bytes(before))) throw new IOException("process identity changed during observation");
                var name = $"frame-{i:D3}.png"; using (var f = new FileStream(Path.Combine(output, name), FileMode.CreateNew)) f.Write(frame);
                frames.Add(new JsonObject { ["sample"] = i, ["elapsed_ms"] = timer.ElapsedMilliseconds, ["window_or_shell_host"] = host.ToInt64(), ["bounds"] = bounds.Json(), ["frame_path"] = name, ["frame_sha256"] = Canonical.Sha(frame), ["environment"] = Desktop.EnvironmentFacts(host), ["semantics"] = tree });
                if (i + 1 < samples) Thread.Sleep(interval);
            }
            JsonObject? motionRecord = null;
            if (motionRequest)
                motionRecord = MotionSampler.Capture(request, output, process.Id, motionHost, motionBounds, motionRemeasure!, () =>
                {
                    Desktop.CheckDesktop();
                    if (!JsonNode.DeepEquals(before, Desktop.ProcessIdentity(process))) throw new IOException("motion process identity changed");
                }, diagnostics);
            JsonObject? presentationRecord = null;
            if (presentationRequest)
            {
                var roi = new DxgiInterop.Rect { L = motionBounds.L, T = motionBounds.T, R = motionBounds.R, B = motionBounds.B };
                presentationRecord = PresentationSampler.Capture(request, output, process.Id, motionHost.ToInt64(), motionBounds.Json(),
                    () => new DesktopDuplication(roi), () =>
                    {
                        Desktop.CheckDesktop();
                        if (!JsonNode.DeepEquals(before, Desktop.ProcessIdentity(process))) throw new IOException("presentation process identity changed");
                        if (!motionBounds.Same(motionRemeasure!())) throw new IOException("presentation target rectangle changed");
                        Desktop.ClearRectangle(motionHost, motionBounds);
                    }, Desktop.PresentationForeground, Desktop.PresentationPng, diagnostics);
            }
            var fontFacts = new JsonArray();
            foreach (var item in request["font_files"]!.AsArray())
            {
                if (fontFacts.Count >= 64) throw new IOException("font inventory exceeds 64-file budget");
                var rel = item!.GetValue<string>(); JsonNode entry;
                if (rel.StartsWith("os-fonts/", StringComparison.Ordinal))
                {
                    var fontPath = SafeFile(Environment.GetFolderPath(Environment.SpecialFolder.Fonts), rel[9..]);
                    using var font = new FileStream(fontPath, FileMode.Open, FileAccess.Read, FileShare.Read);
                    if (font.Length > 64 * 1024 * 1024) throw new IOException("font file exceeds inventory size budget");
                    entry = new JsonObject { ["path"] = rel, ["sha256"] = Convert.ToHexString(SHA256.HashData(font)).ToLowerInvariant(), ["size_bytes"] = font.Length };
                }
                else { if (!names.Contains(rel)) throw new IOException("font inventory must reference measured package or OS Fonts files"); entry = measured.First(v => Canonical.Text(v!.AsObject(), "path") == rel)!; }
                fontFacts.Add(new JsonObject { ["file"] = entry.DeepClone(), ["runtime_glyph_binding_verified"] = false });
            }
            var eventRecord = events?.Finish();
            Desktop.CheckDesktop();
            if (!JsonNode.DeepEquals(before, Desktop.ProcessIdentity(process))) throw new IOException("process identity changed before evidence finalization");
            if (eventRecord != null) diagnostics.Write("events.complete", eventRecord.DeepClone().AsObject());
            diagnostics.Write("capture.ready", new JsonObject { ["frames"] = frames.Count, ["foreground_hwnd"] = Desktop.GetForegroundWindow().ToInt64() });
            var result = new JsonObject
            {
                ["schema_version"] = presentationRequest ? "uios.windows-probe-observation/v0.13" : motionRequest ? "uios.windows-probe-observation/v0.12" : eventRequest ? "uios.windows-probe-observation/v0.11" : "uios.windows-probe-observation/v0.10", ["request"] = request.DeepClone(), ["request_sha256"] = Canonical.Sha(Canonical.Bytes(request)),
                ["captured_at"] = DateTimeOffset.UtcNow.ToString("yyyy-MM-dd'T'HH:mm:ss'Z'"), ["observer_executable_sha256"] = Canonical.Sha(File.ReadAllBytes(Environment.ProcessPath!)), ["observer_assembly_sha256"] = Canonical.Sha(File.ReadAllBytes(typeof(Program).Assembly.Location)),
                ["process"] = before, ["measured_file_set_sha256"] = Canonical.Sha(Canonical.Bytes(measured)), ["frames"] = frames, ["font_inventory"] = fontFacts,
                ["bridge_file"] = bridge == null ? null : measured.First(v => Canonical.Text(v!.AsObject(), "path") == bridge)!.DeepClone(),
                ["acquisition"] = "normal-user, windowless, readonly native UIA/JAB/Win32/GDI" + (presentationRequest ? " plus distinct DXGI output-present acquisition" : "") + "; no input, clipboard, launch or privilege changes",
                ["process_binding_scope"] = "live PID/start-time/executable path plus read-locked on-disk package; already-loaded JVM classes/resources and memory integrity are not attested",
                ["diagnostics_path"] = ProbeDiagnostics.Filename, ["diagnostics_sha256"] = diagnostics.Seal(),
                ["release_authoritative"] = false, ["machine_parity_passed"] = false, ["release_eligible"] = false
            };
            if (eventRecord != null) result["passive_events"] = eventRecord;
            if (motionRecord != null) result["motion_capture"] = motionRecord;
            if (presentationRecord != null) result["presentation_capture"] = presentationRecord;
            Canonical.SaveNew(Path.Combine(output, "observation.json"), result);
        }
        finally { foreach (var f in handles) f.Dispose(); }
    }
}
