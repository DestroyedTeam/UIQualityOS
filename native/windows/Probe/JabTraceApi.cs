using System.Runtime.InteropServices;

// Objects delivered by callbacks are owned references, not stable Java IDs.
internal sealed record JabEvent(string Kind, int Vm, long Event, long Source,
    long Old = 0, long New = 0, int OldPosition = 0, int NewPosition = 0);
internal interface IJabTraceApi
{
    int Root(nint hwnd, out int vm, out long context);
    int Focus(nint hwnd, out int vm, out long context);
    long Top(int vm, long context);
    nint Hwnd(int vm, long context);
    int Same(int vm, long a, long b);
    int Context(int vm, long context, out JabReader.Context value);
    int Text(int vm, long context, out JabReader.TextInfo value, int x, int y);
    int Attributes(int vm, long context, int index, out JabReader.TextAttributes value);
    int Rect(int vm, long context, out JabReader.TextRect value, int index);
    void Release(int vm, long context);
    void Subscribe(string kind, Action<JabEvent>? receive);
    void Pump();
}

internal sealed partial class JabReader
{
    [StructLayout(LayoutKind.Sequential)] internal struct TextRect { public int x, y, width, height; }
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate long TopObject(int vm, long context);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate nint ObjectWindow(int vm, long context);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate int CharacterRect(int vm, long context, out TextRect rect, int index);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate void SimpleCallback(int vm, long evt, long source);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate void CaretCallback(int vm, long evt, long source, int oldPosition, int newPosition);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate void DescendentCallback(int vm, long evt, long source, long oldObject, long newObject);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate void SetCallback(nint callback);

    internal IJabTraceApi TraceApi() => new TraceAdapter(this);
    sealed class TraceAdapter : IJabTraceApi
    {
        readonly JabReader reader; readonly TopObject top; readonly ObjectWindow window; readonly CharacterRect rect;
        readonly Root focused; readonly SameObject same; readonly TextDetails text;
        readonly Dictionary<string, SetCallback> setters = new(StringComparer.Ordinal);
        // Keep reverse-P/Invoke delegates rooted until every setter(NULL) returns.
        readonly Dictionary<string, Delegate> callbacks = new(StringComparer.Ordinal);
        internal TraceAdapter(JabReader reader)
        {
            this.reader = reader;
            top = reader.Api<TopObject>("getTopLevelObject"); window = reader.Api<ObjectWindow>("getHWNDFromAccessibleContext");
            rect = reader.Api<CharacterRect>("getAccessibleTextRect");
            focused = reader.Api<Root>("getAccessibleContextWithFocus"); same = reader.Api<SameObject>("isSameObject");
            text = reader.Api<TextDetails>("getAccessibleTextInfo");
            foreach (var pair in JabTracePolicy.Setters) setters.Add(pair.Key, reader.Api<SetCallback>(pair.Value));
        }
        public int Root(nint h, out int vm, out long c) => reader.root(h, out vm, out c);
        public int Focus(nint h, out int vm, out long c) => focused(h, out vm, out c);
        public long Top(int vm, long c) => top(vm, c);
        public nint Hwnd(int vm, long c) => window(vm, c);
        public int Same(int vm, long a, long b) => same(vm, a, b);
        public int Context(int vm, long c, out Context value) => reader.info(vm, c, out value);
        public int Text(int vm, long c, out TextInfo value, int x, int y) => text(vm, c, out value, x, y);
        public int Attributes(int vm, long c, int index, out TextAttributes value) => reader.attrs(vm, c, index, out value);
        public int Rect(int vm, long c, out TextRect value, int index) => rect(vm, c, out value, index);
        public void Release(int vm, long c) => reader.release(vm, c);
        public void Pump() => JabReader.Pump();
        public void Subscribe(string kind, Action<JabEvent>? receive)
        {
            if (receive is null) { setters[kind](0); callbacks.Remove(kind); return; }
            Delegate callback = kind switch
            {
                "active_descendent" => new DescendentCallback((vm, e, s, a, b) => receive(new(kind, vm, e, s, a, b))),
                "caret" => new CaretCallback((vm, e, s, a, b) => receive(new(kind, vm, e, s, OldPosition: a, NewPosition: b))),
                _ => new SimpleCallback((vm, e, s) => receive(new(kind, vm, e, s)))
            };
            callbacks.Add(kind, callback); setters[kind](Marshal.GetFunctionPointerForDelegate(callback));
        }
    }
}
