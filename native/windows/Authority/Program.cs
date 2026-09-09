using System.Diagnostics;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Security.Cryptography;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

internal static class Program
{
    internal static readonly string Home = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "UI Quality OS");
    static readonly string KeysDir = Path.Combine(Home, "keys");
    static int Main(string[] args)
    {
        try
        {
            if (args.Length == 0 || args is ["--help"] or ["help"])
            {
                Console.WriteLine("UIOSAuthority 0.9.0 (Windows runtime validation pending)\nCommands:\n  install-tools <package-directory> <manifest-sha256>\n  install-root <public-file> <expected-sha256> [previous-sha256]\n  stage-build <source-package-directory> <native-request.json>\n  create-key <root|implementer|reviewer|human|capture> <identity> <public-output>\n  enroll <root-key-id> <public-descriptor> <output>\n  sign-approval <key-id> <request> <output>\n  capture <capture-key-id> <request> <new-output-directory>\n  self-test\nRaw native capture is NOT a full-lane release adapter.");
                return 0;
            }
            if (args.Length == 1 && args[0] == "self-test") { SelfTest(); return 0; }
            if (!OperatingSystem.IsWindows()) throw new PlatformNotSupportedException("Windows authority requires Windows; no emulated pass");
            if (args.Length == 3 && args[0] == "install-tools") { Installer.Tools(args[1], args[2]); return 0; }
            RequireOperator();
            switch (args[0])
            {
                case "install-root" when args.Length is 3 or 4: Installer.Root(args[1], args[2], args.Length == 4 ? args[3] : null); break;
                case "stage-build" when args.Length == 3: Installer.StageBuild(args[1], args[2]); break;
                case "create-key" when args.Length == 4: CreateKey(args[1], args[2], args[3]); break;
                case "enroll" when args.Length == 4: Enroll(args[1], args[2], args[3]); break;
                case "sign-approval" when args.Length == 4: Approve(args[1], args[2], args[3]); break;
                case "capture" when args.Length == 4: NativeCapture.Run(args[1], args[2], args[3]); break;
                default: throw new ArgumentException("unknown command/argument count");
            }
            return 0;
        }
        catch (Exception e) { Console.Error.WriteLine(e.GetType().Name + ": " + e.Message); return 1; }
    }
    internal static void RequireOperator()
    {
        if (!Environment.UserInteractive || Console.IsInputRedirected || Console.IsOutputRedirected)
            throw new InvalidOperationException("operator-owned interactive console required; stdin automation/signing service is unsupported");
        using var identity = WindowsIdentity.GetCurrent();
        if (!new WindowsPrincipal(identity).IsInRole(WindowsBuiltInRole.Administrator))
            throw new InvalidOperationException("owner must open a separate elevated authority console; agent must not elevate itself");
        RequireProtectedDirectory(Home); RequireProtectedDirectory(AppContext.BaseDirectory);
        // No product, plugin or working-directory assemblies may be loaded as the authority.
        if (!Path.GetFullPath(AppContext.BaseDirectory).StartsWith(Home + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("run the administrator-installed tool under Program Files/UI Quality OS");
    }
    internal static void RequireProtectedDirectory(string directory)
    {
        var info = new DirectoryInfo(directory);
        do
        {
            if (!info.Exists || (info.Attributes & FileAttributes.ReparsePoint) != 0) throw new IOException("protected directory missing or reparse point");
            ValidateAcl(info.GetAccessControl());
            info = info.Parent;
        } while (info != null && (string.Equals(info.FullName, Home, StringComparison.OrdinalIgnoreCase) || info.FullName.StartsWith(Home + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase)));
    }
    internal static void RequireProtectedFile(string path)
    {
        var info = new FileInfo(path);
        if (!info.Exists || (info.Attributes & FileAttributes.ReparsePoint) != 0) throw new IOException("protected file missing or reparse point");
        RequireProtectedDirectory(info.DirectoryName!); ValidateAcl(info.GetAccessControl());
    }
    static void ValidateAcl(FileSystemSecurity acl)
    {
        string[] trusted = { "S-1-5-18", "S-1-5-32-544", "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464" };
        if (!trusted.Contains(acl.GetOwner(typeof(SecurityIdentifier))?.Value ?? "")) throw new IOException("directory owner is not a protected system/admin principal");
        var rules = acl.GetAccessRules(true, true, typeof(SecurityIdentifier));
        if (rules.Count == 0) throw new IOException("empty/unreadable ACL");
        foreach (FileSystemAccessRule rule in rules) if (rule.AccessControlType == AccessControlType.Allow && !trusted.Contains(rule.IdentityReference.Value) &&
            (rule.PropagationFlags & PropagationFlags.InheritOnly) == 0 &&
            (rule.FileSystemRights & (FileSystemRights.Write | FileSystemRights.Delete | FileSystemRights.DeleteSubdirectoriesAndFiles | FileSystemRights.ChangePermissions | FileSystemRights.TakeOwnership)) != 0)
                throw new IOException("non-administrator has mutation access to authority files");
    }
    internal static string Role(string id)
    {
        if (!Regex.IsMatch(id, @"^(authority-root|implementation-agent|independent-agent|human-designer|human-user|native-capture):[A-Za-z0-9._-]+$")) throw new InvalidDataException("invalid scoped identity");
        return id.Split(':')[0] switch { "authority-root" => "root", "implementation-agent" => "implementer", "independent-agent" or "human-designer" => "reviewer", "human-user" => "human", _ => "capture" };
    }
    static JsonObject PublicKey(RSA rsa)
    {
        var p = rsa.ExportParameters(false);
        return new JsonObject
        {
            ["scheme"] = "rsa-pkcs1v15-sha256",
            ["key_id"] = Canonical.Sha(rsa.ExportSubjectPublicKeyInfo())[..16],
            ["modulus_hex"] = Convert.ToHexString(p.Modulus!).ToLowerInvariant(),
            ["exponent"] = 65537
        };
    }
    static void CreateKey(string role, string identity, string output)
    {
        if (Role(identity) != role) throw new InvalidDataException("role and identity disagree");
        if (File.Exists(output)) throw new IOException("output already exists");
        Confirm("Create NON-EXPORTABLE Windows CNG signing key. This is a new authority, NOT a replacement for an old pinned hash.", new JsonObject { ["role"] = role, ["identity"] = identity });
        Directory.CreateDirectory(KeysDir); RequireProtectedDirectory(KeysDir);
        var parameters = new CngKeyCreationParameters
        {
            Provider = CngProvider.MicrosoftSoftwareKeyStorageProvider,
            KeyCreationOptions = CngKeyCreationOptions.MachineKey,
            ExportPolicy = CngExportPolicies.None,
            KeyUsage = CngKeyUsages.Signing,
            UIPolicy = new CngUIPolicy(CngUIProtectionLevels.ForceHighProtection, "UI Quality OS", $"Sign as {identity}", "Inspect the exact artifact digest in the authority console before authorizing.")
        };
        parameters.Parameters.Add(new CngProperty("Length", BitConverter.GetBytes(3072), CngPropertyOptions.None));
        var security = new RawSecurityDescriptor("O:BAG:BAD:P(A;;GA;;;SY)(A;;GA;;;BA)"); var descriptor = new byte[security.BinaryLength]; security.GetBinaryForm(descriptor, 0);
        parameters.Parameters.Add(new CngProperty("Security Descr", descriptor, (CngPropertyOptions)4));
        var name = "UIOSAuthority.v09." + Guid.NewGuid().ToString("N");
        using var key = CngKey.Create(CngAlgorithm.Rsa, name, parameters); CheckKey(key);
        using var rsa = new RSACng(key); var verification = PublicKey(rsa); var id = Canonical.Text(verification, "key_id");
        var record = new JsonObject { ["role"] = role, ["identity"] = identity, ["key_name"] = name, ["verification"] = verification.DeepClone() };
        var recordPath = Path.Combine(KeysDir, id + ".json");
        Canonical.SaveNew(recordPath, record); Installer.ProtectFile(recordPath);
        JsonObject export;
        if (role == "root") export = new JsonObject { ["schema_version"] = "uios.trust-root/v0.5", ["key_id"] = id, ["algorithm"] = "rsa-pkcs1v15-sha256", ["modulus_hex"] = verification["modulus_hex"]!.DeepClone(), ["exponent"] = 65537 };
        else export = new JsonObject { ["schema_version"] = role == "capture" ? "uios.native-enrollment/v0.9" : "uios.identity-enrollment/v0.5", ["identity"] = identity, ["role"] = role, ["trust_level"] = "root_attested", ["verification"] = verification.DeepClone() };
        Canonical.SaveNew(output, export);
        Console.WriteLine($"Created public descriptor {output}; key id {id}; SHA256 {Canonical.Sha(File.ReadAllBytes(output))}. Private key is CNG non-exportable; native capture is not full-lane release authority.");
    }
    static void CheckKey(CngKey key)
    {
        if (!key.IsMachineKey || key.ExportPolicy != CngExportPolicies.None || key.KeyUsage != CngKeyUsages.Signing ||
            (key.UIPolicy.ProtectionLevel & CngUIProtectionLevels.ForceHighProtection) == 0 || key.Algorithm != CngAlgorithm.Rsa)
            throw new CryptographicException("key must be machine-scoped, non-exportable, signing-only RSA with per-use user prompting; no fallback");
    }
    internal static JsonObject KeyRecord(string id, string role)
    {
        if (!Regex.IsMatch(id, "^[a-f0-9]{16}$")) throw new InvalidDataException("invalid key id");
        RequireProtectedDirectory(KeysDir);
        var path = Path.Combine(KeysDir, id + ".json"); RequireProtectedFile(path);
        var record = Canonical.Load(path);
        if (Canonical.Text(record, "role") != role || Role(Canonical.Text(record, "identity")) != role) throw new InvalidDataException("key cannot be used for another authority role");
        return record;
    }
    internal static void Sign(JsonObject payload, string purpose, JsonObject record, string field = "attestation")
    {
        if (payload.ContainsKey(field)) throw new InvalidDataException("refuse to replace an existing signature");
        using var key = CngKey.Open(Canonical.Text(record, "key_name"), CngProvider.MicrosoftSoftwareKeyStorageProvider, CngKeyOpenOptions.MachineKey);
        CheckKey(key); using var rsa = new RSACng(key);
        if (!JsonNode.DeepEquals(PublicKey(rsa), record["verification"])) throw new CryptographicException("stored public key does not match protected CNG key");
        var message = Canonical.Bytes(new JsonObject { ["purpose"] = purpose, ["payload"] = payload.DeepClone() });
        var signature = rsa.SignData(message, HashAlgorithmName.SHA256, RSASignaturePadding.Pkcs1);
        payload[field] = new JsonObject { ["scheme"] = "rsa-pkcs1v15-sha256", ["key_id"] = record["verification"]!["key_id"]!.DeepClone(), ["signature"] = Convert.ToHexString(signature).ToLowerInvariant() };
    }
    static void Enroll(string rootId, string descriptorPath, string output)
    {
        var root = KeyRecord(rootId, "root"); var descriptor = Canonical.Load(descriptorPath);
        Canonical.Keys(descriptor, "schema_version", "identity", "role", "trust_level", "verification");
        var role = Role(Canonical.Text(descriptor, "identity"));
        if (role == "root" || Canonical.Text(descriptor, "role") != role || Canonical.Text(descriptor, "trust_level") != "root_attested") throw new InvalidDataException("invalid enrollment identity/role");
        string schema = role == "capture" ? "uios.native-enrollment/v0.9" : "uios.identity-enrollment/v0.5";
        if (Canonical.Text(descriptor, "schema_version") != schema) throw new InvalidDataException("invalid enrollment schema");
        var pub = descriptor["verification"]!.AsObject(); Canonical.Keys(pub, "scheme", "key_id", "modulus_hex", "exponent");
        if (Canonical.Text(pub, "scheme") != "rsa-pkcs1v15-sha256" || pub["exponent"]!.GetValue<int>() != 65537) throw new InvalidDataException("RSA verification descriptor required");
        using (var rsa = RSA.Create())
        {
            rsa.ImportParameters(new RSAParameters { Modulus = Convert.FromHexString(Canonical.Text(pub, "modulus_hex")), Exponent = new byte[] { 1, 0, 1 } });
            if (rsa.KeySize < 2048 || !JsonNode.DeepEquals(pub, PublicKey(rsa))) throw new CryptographicException("public key id/strength mismatch");
        }
        if (JsonNode.DeepEquals(pub, root["verification"])) throw new InvalidDataException("root cannot alias an operational signing key");
        var registry = Path.Combine(Home, "enrolled"); Directory.CreateDirectory(registry); RequireProtectedDirectory(registry);
        var keyId = Canonical.Text(pub, "key_id"); var registryFile = Path.Combine(registry, keyId + ".json");
        if (File.Exists(registryFile)) throw new IOException("key already enrolled; no role alias/re-enrollment in place");
        Confirm("Enroll this distinct principal. Confirm ownership and independence OUTSIDE the implementing agent. Capture enrollment authorizes raw observations only, never a generic adapter/pass signer.", descriptor);
        Sign(descriptor, role == "capture" ? "native-enrollment" : "identity-enrollment", root, "trust_attestation");
        Canonical.SaveNew(registryFile, descriptor); Installer.ProtectFile(registryFile); Canonical.SaveNew(output, descriptor);
    }
    internal static void Confirm(string explanation, JsonObject payload)
    {
        var digest = Canonical.Sha(Canonical.Bytes(payload));
        Console.WriteLine(explanation); Console.WriteLine(payload.ToJsonString(new() { WriteIndented = true })); Console.WriteLine("SHA256: " + digest);
        Console.Write("Type APPROVE " + digest + " only after inspecting the exact evidence: ");
        if (Console.ReadLine() != "APPROVE " + digest) throw new OperationCanceledException("operator did not approve exact payload");
    }
    internal static string ApprovalRole(string purpose) => purpose switch { "implementation-principal" => "implementer", "fidelity-review" or "capability-resolution" => "reviewer", "fidelity-human" => "human", _ => throw new InvalidDataException("this is not an allowed approval purpose; arbitrary messages/captures cannot be signed") };
    static void Approve(string keyId, string requestPath, string output)
    {
        var request = Canonical.Load(requestPath); Canonical.Keys(request, "schema_version", "purpose", "payload", "payload_sha256");
        if (Canonical.Text(request, "schema_version") != "uios.signing-request/v0.9") throw new InvalidDataException("invalid request schema");
        var purpose = Canonical.Text(request, "purpose"); var role = ApprovalRole(purpose); var payload = request["payload"]!.AsObject();
        if (Canonical.Text(request, "payload_sha256") != Canonical.Sha(Canonical.Bytes(payload))) throw new InvalidDataException("request payload hash changed");
        var record = KeyRecord(keyId, role); var identityField = role == "implementer" ? "implementer" : "reviewer";
        if (Canonical.Text(payload, identityField) != Canonical.Text(record, "identity") || payload.ContainsKey("attestation")) throw new InvalidDataException("receipt identity/signature mismatch");
        var expectedSchema = purpose == "capability-resolution" ? "uios.capability-resolution/v0.9" : role switch { "implementer" => "uios.implementation-principal/v0.5", "reviewer" => "uios.fidelity-review/v0.5", _ => "uios.fidelity-human/v0.5" };
        if (Canonical.Text(payload, "schema_version") != expectedSchema) throw new InvalidDataException("receipt schema mismatch");
        if (purpose == "capability-resolution")
        {
            foreach (string field in new[] { "parent_stage_sha256", "successor_contract_sha256", "successor_context_sha256", "successor_style_fit_sha256" }) Canonical.Hash(Canonical.Text(payload, field));
            if (payload["resolutions"] is not JsonArray resolutions || resolutions.Count == 0) throw new InvalidDataException("all original capability resolutions are required");
        }
        else if (role != "implementer" && payload["roots"] is not JsonObject) throw new InvalidDataException("exact evidence roots are required");
        if (role == "human")
        {
            if (payload["user_presence"] is not null) throw new InvalidDataException("caller cannot assert human presence");
            payload["user_presence"] = new JsonObject { ["method"] = "elevated-owner-console-and-cng-force-high-protection", ["challenge"] = Convert.ToHexString(RandomNumberGenerator.GetBytes(32)).ToLowerInvariant(), ["verified"] = true };
        }
        payload["issued_at"] = DateTimeOffset.UtcNow.ToString("yyyy-MM-dd'T'HH:mm:ss'Z'");
        Confirm("This signs a factual approval, NOT an automatic pass. Reviewer/human must inspect exact artifacts and perform required tasks. Core will recompute every gate and reject stale/failed evidence.", payload);
        Sign(payload, purpose, record); Canonical.SaveNew(output, payload);
    }
    static void SelfTest()
    {
        var x = new JsonObject { ["z"] = "你好\n😀", ["a"] = new JsonArray(2, true, null) };
        var expected = "{\"a\":[2,true,null],\"z\":\"你好\\n😀\"}\n";
        if (System.Text.Encoding.UTF8.GetString(Canonical.Bytes(x)) != expected) throw new Exception("canonical test failed");
        if (Role("human-user:owner") != "human" || ApprovalRole("fidelity-review") != "reviewer") throw new Exception("role mapping failed");
        foreach (var forbidden in new[] { "adapter-capture", "native-capture", "identity-enrollment", "unrestricted" })
        {
            try { ApprovalRole(forbidden); throw new Exception("generic signing accepted"); } catch (InvalidDataException) { }
        }
        using var rsa = RSA.Create(2048); var m = Canonical.Bytes(x); var sig = rsa.SignData(m, HashAlgorithmName.SHA256, RSASignaturePadding.Pkcs1);
        if (!rsa.VerifyData(m, sig, HashAlgorithmName.SHA256, RSASignaturePadding.Pkcs1)) throw new Exception("RSA test failed");
        Console.WriteLine("5 protocol self-tests passed; no Windows/CNG/GUI authority exercised");
    }
}
