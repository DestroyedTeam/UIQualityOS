using System.Runtime.InteropServices;
using System.Text.Json.Nodes;

internal static class JabPolicyTests
{
    internal static int Run()
    {
        int checks = 0;
        void Check(bool condition) { if (!condition) throw new Exception("JAB observation policy regression at check " + checks); checks++; }
        void Reject(Action action) { bool rejected = false; try { action(); } catch (IOException) { rejected = true; } Check(rejected); }
        string Status(JsonObject value) => value["status"]!.GetValue<string>();
        ushort[] Buffer(string text, int size)
        {
            ushort[] result = new ushort[size]; for (int i = 0; i < text.Length; i++) result[i] = text[i]; return result;
        }
        Check(Marshal.SizeOf<JabReader.TextInfo>() == 12);
        Check(Marshal.OffsetOf<JabReader.TextInfo>("caretIndex").ToInt32() == 4);
        Check(Marshal.OffsetOf<JabReader.TextInfo>("indexAtPoint").ToInt32() == 8);
        Check(Marshal.SizeOf<JabReader.TextSelection>() == 2056);
        Check(Marshal.OffsetOf<JabReader.TextSelection>("end").ToInt32() == 4);
        Check(Marshal.OffsetOf<JabReader.TextSelection>("text").ToInt32() == 8);
        Reject(() => JabObservationPolicy.PlanRange(-1, 100));
        Reject(() => JabObservationPolicy.PlanRange(1, -1));
        Reject(() => JabObservationPolicy.PlanRange(1, JabObservationPolicy.MaxTextUnits + 1));
        Check(JabObservationPolicy.PlanRange(0, 1024) is null);
        Check(JabObservationPolicy.PlanRange(10, 1) is null);
        var one = JabObservationPolicy.PlanRange(1, 1024)!.Value;
        Check(one.Start == 0 && one.EndInclusive == 0 && one.BufferUnits == 2 && !one.Truncated);
        var max = JabObservationPolicy.PlanRange(int.MaxValue, JabObservationPolicy.MaxTextUnits)!.Value;
        Check(max.RequestedUnits == 1023 && max.BufferUnits == 1024 && max.Truncated);
        var restricted = JabObservationPolicy.PlanRange(20, 5)!.Value;
        Check(restricted.EndInclusive == 3 && restricted.BufferUnits == 5 && restricted.Truncated);
        Check(JabObservationPolicy.ValidTextInfo(0, 0, -1));
        Check(JabObservationPolicy.ValidTextInfo(3, 3, 2));
        Check(!JabObservationPolicy.ValidTextInfo(-1, -1, -1));
        Check(!JabObservationPolicy.ValidTextInfo(3, 4, 0));
        Check(!JabObservationPolicy.ValidTextInfo(3, 1, 3));
        Check(!JabObservationPolicy.ValidTextInfo(0, 0, 0));
        var measured = JabObservationPolicy.RangeResult(1, one, Buffer("字", 2));
        Check(Status(measured) == "observed" && measured["text"]!.GetValue<string>() == "字");
        Check(measured["text_utf16le_base64"]!.GetValue<string>() == Convert.ToBase64String(new byte[] { 0x57, 0x5B }));
        var failed = JabObservationPolicy.RangeResult(0, one, new ushort[] { 65, 0 });
        Check(Status(failed) == "failed" && failed["text"] is null);
        Check(Status(JabObservationPolicy.RangeResult(1, one, new ushort[] { 65, 66 })) == "partial");
        Check(Status(JabObservationPolicy.RangeResult(1, one, new ushort[] { 0, 0 })) == "partial");
        Check(Status(JabObservationPolicy.RangeResult(1, restricted, Buffer("abcd", 5))) == "truncated");
        var rawSurrogate = JabObservationPolicy.RangeResult(1, one, new ushort[] { 0xD800, 0 });
        Check(rawSurrogate["text_utf16le_base64"]!.GetValue<string>() == "ANg=");
        Check(JsonNode.Parse(rawSurrogate.ToJsonString())!["text_utf16le_base64"]!.GetValue<string>() == "ANg=");
        Reject(() => JabObservationPolicy.RangeResult(1, new(0, 0, 1, false), new ushort[] { 65 }));
        Reject(() => JabObservationPolicy.Decode(new ushort[1025]));
        var emptySelection = JabObservationPolicy.SelectionResult(1, 0, 0, 0, new ushort[1024]);
        Check(Status(emptySelection) == "no_selection");
        Check(Status(JabObservationPolicy.SelectionResult(1, -1, -1, 1, new ushort[1024])) == "unavailable");
        Check(Status(JabObservationPolicy.SelectionResult(0, 0, 0, 1, Buffer("x", 1024))) == "failed");
        Check(Status(JabObservationPolicy.SelectionResult(1, 0, 1, 1, Buffer("x", 1024))) == "observed");
        Check(Status(JabObservationPolicy.SelectionResult(1, 0, 2, 1, Buffer("x", 1024))) == "partial");
        Check(Status(JabObservationPolicy.SelectionResult(1, 0, 0, 1, Buffer("x", 1024))) == "partial");
        Check(Status(JabObservationPolicy.SelectionResult(1, 0, 1, 3, Buffer("abc", 1024))) == "partial");
        Check(Status(JabObservationPolicy.SelectionResult(1, -1, 0, 1, new ushort[1024])) == "partial");
        Check(Status(JabObservationPolicy.SelectionResult(1, 0, 3000, 3000, Buffer(new string('a', 1023), 1024))) == "truncated");
        Check(Status(JabObservationPolicy.SelectionResult(1, 0, 1024, 1024, Enumerable.Repeat((ushort)65, 1024).ToArray())) == "partial");
        Check(JabObservationPolicy.FocusStatus(false, null, 4, 0, 0) == "unavailable");
        Check(JabObservationPolicy.FocusStatus(true, null, 4, 0, 0) == "budget_exhausted");
        Check(JabObservationPolicy.FocusStatus(true, 0, 4, 4, 99) == "failed");
        Check(JabObservationPolicy.FocusStatus(true, 1, 4, 4, 0) == "no_focus");
        Check(JabObservationPolicy.FocusStatus(true, 1, 4, 5, 99) == "foreign_vm");
        Check(!JabObservationPolicy.CanCompareFocus("foreign_vm", 4, 5, 99));
        Check(!JabObservationPolicy.CanCompareFocus("failed", 4, 4, 99));
        Check(JabObservationPolicy.CanCompareFocus("observed", 4, 4, 99));
        Check(JabObservationPolicy.SameObjectStatus(0) == "not_same_or_unavailable");
        Check(JabObservationPolicy.SameObjectStatus(1) == "same_object_observed");
        Check(JabObservationPolicy.SameObjectStatus(null) == "not_queried");
        var budget = new JabObservationPolicy.Budget();
        for (int i = 0; i < JabObservationPolicy.MaxQueryCalls; i++) if (!budget.TryQuery(0)) throw new Exception("premature query budget");
        Check(!budget.TryQuery(0) && budget.Exhausted && budget.Queries == JabObservationPolicy.MaxQueryCalls);
        budget = new(); Check(!budget.TryQuery(JabObservationPolicy.MaxDurationMs) && budget.Exhausted);
        budget = new(); Check(budget.TryQuery(1)); budget.AfterQuery(JabObservationPolicy.MaxDurationMs); Check(budget.Exhausted);
        Check(!budget.TryQuery(1)); // an expired call must never become observed on a later query
        budget = new(); Reject(() => budget.TryQuery(-1)); Reject(() => budget.ReserveText(-1));
        Reject(() => budget.AfterQuery(-1));
        Check(budget.ReserveText(JabObservationPolicy.MaxTextUnits) && !budget.ReserveText(1) && budget.RemainingTextUnits == 0);
        budget = new();
        for (int i = 0; i < JabObservationPolicy.MaxTextNodes; i++) if (!budget.TryTextNode()) throw new Exception("premature text budget");
        Check(!budget.TryTextNode() && budget.Exhausted && budget.TextNodes == JabObservationPolicy.MaxTextNodes);
        return checks;
    }
}
