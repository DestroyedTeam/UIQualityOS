using System.Text.Json.Nodes;

// Shared by the production entry point and filesystem-only regression fixtures.
// Secondary logging/closing/reporting errors never replace the original failure.
internal static class ProbeRunner
{
    internal static int Execute(string output, Action<ProbeDiagnostics> capture, Func<JsonObject>? failureContext = null)
    {
        ProbeDiagnostics? diagnostics = null;
        try
        {
            diagnostics = new ProbeDiagnostics(output);
            capture(diagnostics);
            diagnostics.Seal();
            return 0;
        }
        catch (Exception primary)
        {
            var secondary = new JsonArray(); var context = new JsonObject(); string? digest = null;
            void Secondary(string stage, Exception error) => secondary.Add(new JsonObject { ["stage"] = stage, ["error"] = ProbeDiagnostics.Error(error) });
            try { context = failureContext?.Invoke() ?? new JsonObject(); }
            catch (Exception e) { Secondary("failure_context", e); }
            try
            {
                if (diagnostics is not null && !diagnostics.IsClosed)
                {
                    var entry = ProbeDiagnostics.Error(primary); entry["context"] = context.DeepClone();
                    diagnostics.Write("probe.failed", entry);
                }
            }
            catch (Exception e) { Secondary("diagnostic_write", e); }
            try { digest = diagnostics?.Seal(); }
            catch (Exception e) { Secondary("diagnostic_seal", e); }
            var report = new JsonObject
            {
                ["schema_version"] = "uios.probe-failure/v0.10.2", ["status"] = "failed",
                ["error"] = primary.GetType().Name + ": " + primary.Message,
                ["primary_error"] = ProbeDiagnostics.Error(primary), ["context"] = context,
                ["diagnostics_path"] = diagnostics is null ? null : ProbeDiagnostics.Filename,
                ["diagnostics_sha256"] = digest, ["diagnostics_closed"] = diagnostics?.IsClosed ?? false,
                ["secondary_errors"] = secondary,
                ["release_authoritative"] = false, ["machine_parity_passed"] = false, ["release_eligible"] = false
            };
            try { Canonical.SaveNew(Path.Combine(output, "error.json"), report); }
            catch (Exception e)
            {
                Secondary("error_report_write", e);
                // Never overwrite an existing error or erase diagnostic bytes.
                // If the destination itself is unwritable, the nonzero exit is
                // the remaining signal; report I/O must not trigger a CLR crash.
                try { Canonical.SaveNew(Path.Combine(output, "error-reporting-failed.json"), report); } catch { }
            }
            return 1;
        }
        finally
        {
            try { diagnostics?.Dispose(); } catch { }
        }
    }
}
