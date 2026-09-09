using System.Security.AccessControl;
using System.Security.Principal;
using System.Security.Cryptography;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

internal static class Installer
{
    internal static void Protect(string dir)
    {
        var acl = new DirectorySecurity(); acl.SetOwner(new SecurityIdentifier("S-1-5-32-544")); acl.SetAccessRuleProtection(true, false);
        foreach (var sid in new[] { "S-1-5-18", "S-1-5-32-544" }) acl.AddAccessRule(new FileSystemAccessRule(new SecurityIdentifier(sid), FileSystemRights.FullControl, InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit, PropagationFlags.None, AccessControlType.Allow));
        acl.AddAccessRule(new FileSystemAccessRule(new SecurityIdentifier("S-1-5-32-545"), FileSystemRights.ReadAndExecute, InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit, PropagationFlags.None, AccessControlType.Allow));
        new DirectoryInfo(dir).SetAccessControl(acl);
    }
    internal static void Ensure(string dir)
    {
        if (!Directory.Exists(dir))
        {
            if (!string.Equals(Path.GetFullPath(dir), Program.Home, StringComparison.OrdinalIgnoreCase)) Ensure(Path.GetDirectoryName(dir)!);
            Directory.CreateDirectory(dir); Protect(dir);
        }
        Program.RequireProtectedDirectory(dir);
    }
    internal static void ProtectFile(string path)
    {
        var acl = new FileSecurity(); acl.SetOwner(new SecurityIdentifier("S-1-5-32-544")); acl.SetAccessRuleProtection(true, false);
        foreach (var sid in new[] { "S-1-5-18", "S-1-5-32-544" }) acl.AddAccessRule(new FileSystemAccessRule(new SecurityIdentifier(sid), FileSystemRights.FullControl, AccessControlType.Allow));
        acl.AddAccessRule(new FileSystemAccessRule(new SecurityIdentifier("S-1-5-32-545"), FileSystemRights.ReadAndExecute, AccessControlType.Allow));
        new FileInfo(path).SetAccessControl(acl); Program.RequireProtectedFile(path);
    }
    internal static void Owner()
    {
        if (!OperatingSystem.IsWindows() || !Environment.UserInteractive || Console.IsInputRedirected || Console.IsOutputRedirected) throw new InvalidOperationException("Windows owner-operated console required");
        using var id = WindowsIdentity.GetCurrent(); if (!new WindowsPrincipal(id).IsInRole(WindowsBuiltInRole.Administrator)) throw new InvalidOperationException("open a separate elevated owner console; no auto-elevation");
    }
    static string SafeFile(string root, string rel)
    {
        if (Path.IsPathRooted(rel) || rel.Contains(':') || rel.Contains('\\') || rel.Split('/').Any(s => s == ".." || s == "." || s.Length == 0)) throw new IOException("unsafe relative manifest path");
        var p = Path.Combine(root, rel); var cursor = new FileInfo(p).Directory;
        while (cursor != null && cursor.FullName.StartsWith(root, StringComparison.OrdinalIgnoreCase))
        {
            if ((cursor.Attributes & FileAttributes.ReparsePoint) != 0) throw new IOException("reparse path in package"); cursor = cursor.Parent;
        }
        if ((File.GetAttributes(p) & FileAttributes.ReparsePoint) != 0) throw new IOException("reparse package file"); return p;
    }
    internal static void Tools(string source, string hash)
    {
        Owner(); Canonical.Hash(hash); source = Path.GetFullPath(source); var manifestPath = SafeFile(source, "manifest.json");
        if (Canonical.Sha(File.ReadAllBytes(manifestPath)) != hash) throw new IOException("manifest digest does not match operator's expected digest");
        var manifest = Canonical.Load(manifestPath); Canonical.Keys(manifest, "schema_version", "runtime", "files");
        if (Canonical.Text(manifest, "schema_version") != "uios.authority-package/v0.9" || Canonical.Text(manifest, "runtime") is not ("win-x64" or "win-arm64")) throw new IOException("unknown package schema/runtime");
        var items = manifest["files"]!.AsArray(); var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var item in items)
        {
            var v = item!.AsObject(); Canonical.Keys(v, "path", "sha256", "size_bytes"); var rel = Canonical.Text(v, "path"); if (!seen.Add(rel)) throw new IOException("duplicate manifest path"); var p = SafeFile(source, rel);
            if (new FileInfo(p).Length != v["size_bytes"]!.GetValue<long>() || Canonical.Sha(File.ReadAllBytes(p)) != Canonical.Text(v, "sha256")) throw new IOException("package file hash/size mismatch");
        }
        var actual = Directory.EnumerateFiles(source, "*", SearchOption.AllDirectories).Select(p => Path.GetRelativePath(source, p).Replace('\\', '/')).ToHashSet(StringComparer.OrdinalIgnoreCase);
        seen.Add("manifest.json"); if (!seen.SetEquals(actual)) throw new IOException("package has unlisted files");
        // Bind the bootstrap assembly itself, not just a neighboring package.
        if (Canonical.Sha(File.ReadAllBytes(typeof(Program).Assembly.Location)) != Canonical.Sha(File.ReadAllBytes(SafeFile(source, "UIOSAuthority.dll")))) throw new IOException("installer is not the reviewed package assembly");
        Program.Confirm("Install these reviewed native tools only. No key, product installation, service, execution-policy change or release approval is created.", manifest);
        Ensure(Program.Home); foreach (var dir in new[] { "tools", "keys", "enrolled", "builds" }) Ensure(Path.Combine(Program.Home, dir));
        var destination = Path.Combine(Program.Home, "tools", hash); if (Directory.Exists(destination)) throw new IOException("version already installed; do not overwrite");
        var stage = destination + ".tmp-" + Guid.NewGuid().ToString("N"); Directory.CreateDirectory(stage); Protect(stage);
        try
        {
            foreach (var rel in seen) { var target = Path.Combine(stage, rel); Ensure(Path.GetDirectoryName(target)!); File.Copy(SafeFile(source, rel), target, false); ProtectFile(target); }
            foreach (var item in items) { var v = item!.AsObject(); if (Canonical.Sha(File.ReadAllBytes(Path.Combine(stage, Canonical.Text(v, "path")))) != Canonical.Text(v, "sha256")) throw new IOException("installed payload digest changed"); }
            Directory.Move(stage, destination);
        }
        finally { if (Directory.Exists(stage)) Directory.Delete(stage, true); }
        Console.WriteLine("Installed native authority at " + destination + ". Rollback: invoke the previous version directory; no keys/root rotated.");
    }
    internal static void Root(string source, string digest, string? previous)
    {
        Canonical.Hash(digest); var value = Canonical.Load(source); Canonical.Keys(value, "schema_version", "key_id", "algorithm", "modulus_hex", "exponent");
        if (Canonical.Text(value, "schema_version") != "uios.trust-root/v0.5" || Canonical.Text(value, "algorithm") != "rsa-pkcs1v15-sha256" || value["exponent"]!.GetValue<int>() != 65537 || !Regex.IsMatch(Canonical.Text(value, "modulus_hex"), "^[a-f0-9]{512,2048}$")) throw new IOException("public-only RSA root required");
        using (var rsa = RSA.Create())
        {
            var modulus = Convert.FromHexString(Canonical.Text(value, "modulus_hex"));
            if (modulus[0] == 0) throw new IOException("non-canonical root modulus");
            rsa.ImportParameters(new RSAParameters { Modulus = modulus, Exponent = new byte[] { 1, 0, 1 } });
            if (rsa.KeySize < 2048 || rsa.KeySize > 8192) throw new IOException("RSA root strength outside supported range");
        }
        var bytes = File.ReadAllBytes(source); if (Canonical.Sha(bytes) != digest) throw new IOException("exact public root digest mismatch; never edit the old frozen pin");
        var target = Path.Combine(Program.Home, "trust-root.json"); string? oldHash = null;
        if (File.Exists(target)) { Program.RequireProtectedFile(target); oldHash = Canonical.Sha(File.ReadAllBytes(target)); if (oldHash != previous) throw new IOException("exact previous root hash required for authorized rotation"); }
        else if (previous != null) throw new IOException("expected old root is missing");
        Program.Confirm("Import public root only. A new hash requires a newly reviewed successor design, not editing any frozen contract.", value);
        if (oldHash != null) { var backup = Path.Combine(Program.Home, "trust-root.previous-" + oldHash + ".json"); if (!File.Exists(backup)) { File.Copy(target, backup, false); ProtectFile(backup); } else { Program.RequireProtectedFile(backup); if (Canonical.Sha(File.ReadAllBytes(backup)) != oldHash) throw new IOException("rollback root differs"); } }
        var tmp = target + ".tmp-" + Guid.NewGuid().ToString("N");
        try { using (var f = new FileStream(tmp, FileMode.CreateNew)) { f.Write(bytes); f.Flush(true); } ProtectFile(tmp); if (oldHash == null) File.Move(tmp, target); else File.Replace(tmp, target, null); Program.RequireProtectedFile(target); }
        finally { if (File.Exists(tmp)) File.Delete(tmp); }
        Console.WriteLine("Installed public root " + digest + ". Run authority.py doctor as the normal user. Formal release remains unverified.");
    }
    internal static void StageBuild(string source, string requestPath)
    {
        var request = Canonical.Load(requestPath); source = Path.GetFullPath(source);
        var expected = Canonical.Text(request, "expected_file_set_sha256"); Canonical.Hash(expected); var files = request["expected_files"]!.AsArray();
        if (Canonical.Sha(Canonical.Bytes(files)) != expected) throw new IOException("file set digest mismatch");
        Ensure(Path.Combine(Program.Home, "builds")); var destination = Path.Combine(Program.Home, "builds", expected);
        if (Directory.Exists(destination)) throw new IOException("staged build exists; inspect it rather than overwriting");
        Program.Confirm("Stage an exact isolated package (does not launch or replace installed app). Request must name the protected destination; prepare it using --guest-build-path.", request);
        if (!string.Equals(Path.GetFullPath(Canonical.Text(request, "build_path")), destination, StringComparison.OrdinalIgnoreCase)) throw new IOException("request protected build path mismatch");
        var stage = destination + ".tmp-" + Guid.NewGuid().ToString("N"); Directory.CreateDirectory(stage); Protect(stage);
        try
        {
            foreach (var item in files)
            {
                var v = item!.AsObject(); var rel = Canonical.Text(v, "path"); var input = SafeFile(source, rel); var target = Path.Combine(stage, rel); Ensure(Path.GetDirectoryName(target)!);
                using var src = new FileStream(input, FileMode.Open, FileAccess.Read, FileShare.Read); using (var dst = new FileStream(target, FileMode.CreateNew)) { src.CopyTo(dst); dst.Flush(true); }
                if (new FileInfo(target).Length != v["size_bytes"]!.GetValue<long>() || Canonical.Sha(File.ReadAllBytes(target)) != Canonical.Text(v, "sha256")) throw new IOException("staged package mismatch");
                ProtectFile(target);
            }
            Directory.Move(stage, destination);
        }
        finally { if (Directory.Exists(stage)) Directory.Delete(stage, true); }
        Console.WriteLine("Staged read-only-to-product package at " + destination + ". No app was launched.");
    }
}
