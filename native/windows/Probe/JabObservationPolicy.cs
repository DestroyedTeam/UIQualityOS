using System.Text.Json.Nodes;

// Pure bounds/interpretation only. The caller must supply actual JAB results;
// no name, HWND, keystroke, or AT speech is substituted for these observations.
internal static class JabObservationPolicy
{
    internal const int MaxNodes = 2000, MaxDepth = 40, MaxQueryCalls = 8192;
    internal const int MaxDurationMs = 8000, MaxTextNodes = 128;
    internal const int MaxTextUnits = 32768, MaxRangeUnits = 1023, SelectionBufferUnits = 1024;

    internal readonly record struct Range(int Start, int EndInclusive, short BufferUnits, bool Truncated)
    {
        internal int RequestedUnits => EndInclusive - Start + 1;
    }

    internal static Range? PlanRange(int characterCount, int remainingUnits)
    {
        if (characterCount < 0 || remainingUnits < 0 || remainingUnits > MaxTextUnits)
            throw new IOException("invalid JAB text count/budget");
        if (characterCount == 0 || remainingUnits < 2) return null;
        // OpenJDK range endpoints are inclusive; leave one UTF-16 unit for NUL.
        // The JAB len is a signed native short, not a byte count or a jint.
        int count = Math.Min(characterCount, Math.Min(MaxRangeUnits, remainingUnits - 1));
        return new(0, count - 1, checked((short)(count + 1)), count < characterCount);
    }

    internal static bool ValidTextInfo(int count, int caret, int atPoint) =>
        count >= 0 && caret >= -1 && caret <= count && atPoint >= -1 &&
        (atPoint == -1 || atPoint < count);

    internal sealed class Budget
    {
        internal int Queries { get; private set; }
        internal int TextNodes { get; private set; }
        internal int ReservedTextUnits { get; private set; }
        internal bool Exhausted { get; private set; }
        internal bool QueryBudgetExhausted { get; private set; }
        internal int RemainingTextUnits => MaxTextUnits - ReservedTextUnits;
        internal bool TryQuery(long elapsedMs)
        {
            if (elapsedMs < 0) throw new IOException("invalid JAB elapsed time");
            if (QueryBudgetExhausted || elapsedMs >= MaxDurationMs || Queries >= MaxQueryCalls)
            { Exhausted = QueryBudgetExhausted = true; return false; }
            Queries++; return true;
        }
        internal void AfterQuery(long elapsedMs)
        {
            if (elapsedMs < 0) throw new IOException("invalid JAB elapsed time");
            if (elapsedMs >= MaxDurationMs) Exhausted = QueryBudgetExhausted = true;
        }
        internal bool TryTextNode()
        {
            if (TextNodes >= MaxTextNodes) { Exhausted = true; return false; }
            TextNodes++; return true;
        }
        internal bool ReserveText(int units)
        {
            if (units < 0) throw new IOException("negative JAB text reservation");
            if (units > RemainingTextUnits) { Exhausted = true; return false; }
            ReservedTextUnits += units; return true;
        }
    }

    internal static JsonObject Missing(string source, string status, string reason) => new()
    {
        ["source"] = source, ["status"] = status, ["reason"] = reason,
        ["api_return"] = null, ["text"] = null, ["text_utf16le_base64"] = null,
        ["truncated"] = null
    };

    internal static (string Text, string RawBase64, bool Terminated, int Units) Decode(ushort[] buffer)
    {
        if (buffer.Length == 0 || buffer.Length > SelectionBufferUnits)
            throw new IOException("unbounded JAB UTF-16 buffer");
        int length = Array.IndexOf(buffer, (ushort)0); bool terminated = length >= 0;
        if (!terminated) length = buffer.Length;
        char[] chars = new char[length]; byte[] raw = new byte[length * 2];
        for (int i = 0; i < length; i++)
        {
            chars[i] = (char)buffer[i]; raw[i * 2] = (byte)buffer[i]; raw[i * 2 + 1] = (byte)(buffer[i] >> 8);
        }
        // The base64 retains exact code units (including an unpaired surrogate)
        // even when JSON's human-readable projection replaces invalid Unicode.
        return (new string(chars), Convert.ToBase64String(raw), terminated, length);
    }

    internal static JsonObject RangeResult(int apiReturn, Range range, ushort[] buffer)
    {
        if (range.Start != 0 || range.RequestedUnits <= 0 || range.RequestedUnits > MaxRangeUnits ||
            range.BufferUnits != range.RequestedUnits + 1 || buffer.Length != range.BufferUnits)
            throw new IOException("invalid JAB bounded range");
        var result = Missing("getAccessibleTextRange", "failed", "JAB returned FALSE; empty text is not inferred");
        result["api_return"] = apiReturn; result["start_index"] = range.Start;
        result["end_index_inclusive"] = range.EndInclusive; result["buffer_utf16_units"] = range.BufferUnits;
        if (apiReturn == 0) return result;
        var decoded = Decode(buffer);
        result["text"] = decoded.Text; result["text_utf16le_base64"] = decoded.RawBase64;
        result["captured_utf16_units"] = decoded.Units; result["nul_terminated"] = decoded.Terminated;
        bool malformed = !decoded.Terminated || decoded.Units != range.RequestedUnits;
        result["truncated"] = range.Truncated || malformed;
        result["status"] = malformed ? "partial" : range.Truncated ? "truncated" : "observed";
        result["reason"] = malformed ? "returned length/termination differs; provider failure or embedded NUL cannot be disambiguated" : null;
        return result;
    }

    internal static JsonObject SelectionResult(int apiReturn, int start, int end, int count, ushort[] buffer)
    {
        if (buffer.Length != SelectionBufferUnits) throw new IOException("invalid JAB selection buffer size");
        var result = Missing("getAccessibleTextSelectionInfo", "failed", "JAB returned FALSE; no-selection is not inferred");
        result["api_return"] = apiReturn;
        if (apiReturn == 0) return result;
        var decoded = Decode(buffer); result["start_index"] = start; result["end_index"] = end;
        result["text"] = decoded.Text; result["text_utf16le_base64"] = decoded.RawBase64;
        result["captured_utf16_units"] = decoded.Units; result["nul_terminated"] = decoded.Terminated;
        result["index_semantics"] = "raw AccessibleText selection offsets, not GetAccessibleTextRange endpoints";
        bool invalid = count < 0 || start < -1 || end < -1 || start > count || end > count ||
            (start == -1) != (end == -1) || (start >= 0 && start > end);
        bool truncated = !decoded.Terminated || decoded.Units >= SelectionBufferUnits - 1 ||
            (start >= 0 && (long)end - start > decoded.Units);
        result["truncated"] = truncated;
        if (invalid || !decoded.Terminated || (start >= 0 && decoded.Units > (long)end - start))
        {
            result["status"] = "partial"; result["reason"] = "invalid or inconsistent selection offsets/buffer";
        }
        else if (start == -1)
        {
            result["status"] = "unavailable"; result["reason"] = "provider returned unavailable selection offsets";
        }
        else
        {
            result["status"] = truncated ? "truncated" : start == end ? "no_selection" : "observed";
            result["reason"] = truncated ? "selection buffer may omit content" : null;
        }
        return result;
    }

    internal static string FocusStatus(bool exportAvailable, int? apiReturn, int rootVm, int focusVm, long context)
    {
        if (!exportAvailable) return "unavailable";
        if (apiReturn is null) return "budget_exhausted";
        if (apiReturn == 0) return "failed";
        if (focusVm != rootVm) return "foreign_vm";
        return context == 0 ? "no_focus" : "observed";
    }

    internal static bool CanCompareFocus(string status, int rootVm, int focusVm, long context) =>
        status == "observed" && rootVm == focusVm && context != 0;

    internal static string SameObjectStatus(int? apiReturn) => apiReturn is null ? "not_queried" :
        apiReturn != 0 ? "same_object_observed" : "not_same_or_unavailable";

    internal static bool Incomplete(JsonObject value) => value["status"]?.GetValue<string>() is
        "failed" or "partial" or "truncated" or "unavailable" or "budget_exhausted" or "foreign_vm";
}
