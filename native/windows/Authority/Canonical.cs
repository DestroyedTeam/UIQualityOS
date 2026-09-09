using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Security.Cryptography;

internal static class Canonical
{
    public static JsonObject Load(string path)
    {
        var bytes = File.ReadAllBytes(path);
        if (bytes.Length > 16 * 1024 * 1024) throw new InvalidDataException("JSON exceeds 16 MiB");
        using var doc = JsonDocument.Parse(bytes); Check(doc.RootElement);
        return JsonNode.Parse(bytes)?.AsObject() ?? throw new InvalidDataException("JSON object required");
    }
    static void Check(JsonElement e)
    {
        if (e.ValueKind == JsonValueKind.Object)
        {
            var names = new HashSet<string>(StringComparer.Ordinal);
            foreach (var p in e.EnumerateObject()) { if (!names.Add(p.Name)) throw new InvalidDataException("duplicate JSON key"); Check(p.Value); }
        }
        else if (e.ValueKind == JsonValueKind.Array) foreach (var v in e.EnumerateArray()) Check(v);
    }
    public static byte[] Bytes(JsonNode value)
    {
        using var d = JsonDocument.Parse(value.ToJsonString()); var b = new StringBuilder(); Write(b, d.RootElement); b.Append('\n'); return new UTF8Encoding(false, true).GetBytes(b.ToString());
    }
    static void Str(StringBuilder b, string s)
    {
        b.Append('"');
        foreach (char c in s)
        {
            switch (c)
            {
                case '"': b.Append("\\\""); break;
                case '\\': b.Append("\\\\"); break;
                case '\b': b.Append("\\b"); break;
                case '\f': b.Append("\\f"); break;
                case '\n': b.Append("\\n"); break;
                case '\r': b.Append("\\r"); break;
                case '\t': b.Append("\\t"); break;
                default: if (c < 32) b.Append("\\u" + ((int)c).ToString("x4")); else b.Append(c); break;
            }
        }
        b.Append('"');
    }
    static void Write(StringBuilder b, JsonElement e)
    {
        switch (e.ValueKind)
        {
            case JsonValueKind.Object:
                b.Append('{'); bool first = true;
                foreach (var p in e.EnumerateObject().OrderBy(x => x.Name, StringComparer.Ordinal))
                {
                    if (p.Name.Any(c => c > 127)) throw new InvalidDataException("signed protocol property names must be ASCII");
                    if (!first) b.Append(','); first = false; Str(b, p.Name); b.Append(':'); Write(b, p.Value);
                }
                b.Append('}'); break;
            case JsonValueKind.Array: b.Append('['); bool initial = true; foreach (var v in e.EnumerateArray()) { if (!initial) b.Append(','); initial = false; Write(b, v); } b.Append(']'); break;
            case JsonValueKind.String: Str(b, e.GetString()!); break;
            case JsonValueKind.Number:
                if (!e.TryGetInt64(out var n)) throw new InvalidDataException("authority protocol requires integer numbers; no ambiguous float canonicalization"); b.Append(n.ToString(System.Globalization.CultureInfo.InvariantCulture)); break;
            case JsonValueKind.True: b.Append("true"); break;
            case JsonValueKind.False: b.Append("false"); break;
            case JsonValueKind.Null: b.Append("null"); break;
            default: throw new InvalidDataException("invalid JSON value");
        }
    }
    public static string Sha(byte[] bytes) => Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
    public static void SaveNew(string path, JsonObject value)
    {
        using var f = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.Read); var b = Bytes(value); f.Write(b); f.Flush(true);
    }
    public static string Text(JsonObject v, string key) => v[key]?.GetValue<string>() ?? throw new InvalidDataException($"missing {key}");
    public static void Keys(JsonObject v, params string[] keys)
    {
        if (!v.Select(p => p.Key).ToHashSet().SetEquals(keys)) throw new InvalidDataException("unknown or missing protocol fields");
    }
    public static void Hash(string value) { if (value.Length != 64 || value.Any(c => !"0123456789abcdef".Contains(c))) throw new InvalidDataException("invalid SHA256"); }
}
