using System.Runtime.InteropServices;

// Slots/signatures checked against microsoft/win32metadata SDK headers at
// 29896383c51d9dd6a2ea0ec6304d095baca9418c. No auto-generated RCW lifetime.
internal static class DxgiInterop
{
    internal const int NotFound = unchecked((int)0x887A0002);
    internal const int WaitTimeout = unchecked((int)0x887A0027);
    internal const int StillDrawing = unchecked((int)0x887A000A);
    internal static readonly Guid Factory1 = new("770aae78-f26f-4dba-a829-253c83d1b387");
    internal static readonly Guid Output1 = new("00cddea8-939b-4b83-a340-a685226666cc");
    internal static readonly Guid Texture2D = new("6f15aaf2-d208-4e89-9ab4-489535d34f9c");

    [StructLayout(LayoutKind.Sequential)] internal struct Rect { internal int L, T, R, B; }
    [StructLayout(LayoutKind.Sequential)] internal struct Point { internal int X, Y; }
    [StructLayout(LayoutKind.Sequential)] internal struct Rational { internal uint Numerator, Denominator; }
    [StructLayout(LayoutKind.Sequential)] internal struct ModeDesc
    { internal uint Width, Height; internal Rational RefreshRate; internal uint Format, ScanlineOrdering, Scaling; }
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)] internal struct OutputDesc
    {
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)] internal string DeviceName;
        internal Rect DesktopCoordinates; internal int AttachedToDesktop; internal uint Rotation; internal nint Monitor;
    }
    [StructLayout(LayoutKind.Sequential)] internal struct DuplicationDesc
    { internal ModeDesc ModeDesc; internal uint Rotation; internal int DesktopImageInSystemMemory; }
    [StructLayout(LayoutKind.Sequential)] internal struct PointerPosition { internal Point Position; internal int Visible; }
    [StructLayout(LayoutKind.Sequential)] internal struct FrameInfo
    {
        internal long LastPresentTime, LastMouseUpdateTime;
        internal uint AccumulatedFrames; internal int RectsCoalesced, ProtectedContentMaskedOut;
        internal PointerPosition PointerPosition; internal uint TotalMetadataBufferSize, PointerShapeBufferSize;
    }
    [StructLayout(LayoutKind.Sequential)] internal struct MoveRect { internal Point SourcePoint; internal Rect DestinationRect; }
    [StructLayout(LayoutKind.Sequential)] internal struct TextureDesc
    { internal uint Width, Height, MipLevels, ArraySize, Format, SampleCount, SampleQuality, Usage, BindFlags, CPUAccessFlags, MiscFlags; }
    [StructLayout(LayoutKind.Sequential)] internal struct Mapped { internal nint Data; internal uint RowPitch, DepthPitch; }
    [StructLayout(LayoutKind.Sequential)] internal struct Box { internal uint Left, Top, Front, Right, Bottom, Back; }
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)] internal struct AdapterDesc
    {
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)] internal string Description;
        internal uint VendorId, DeviceId, SubSysId, Revision;
        internal nuint DedicatedVideoMemory, DedicatedSystemMemory, SharedSystemMemory;
        internal uint LuidLow; internal int LuidHigh; internal uint Flags;
    }

    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    [DllImport("dxgi.dll", ExactSpelling = true)] internal static extern int CreateDXGIFactory1(in Guid iid, out nint factory);
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    [DllImport("d3d11.dll", ExactSpelling = true)] internal static extern int D3D11CreateDevice(
        nint adapter, uint driverType, nint software, uint flags, nint levels, uint levelCount,
        uint sdkVersion, out nint device, out uint featureLevel, out nint context);

    [UnmanagedFunctionPointer(CallingConvention.StdCall)] internal delegate int Query(nint self, in Guid iid, out nint value);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] internal delegate uint Ref(nint self);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] internal delegate int BooleanCall(nint self);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] internal delegate int Enumerate(nint self, uint index, out nint value);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] internal delegate int GetOutputDesc(nint self, out OutputDesc desc);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] internal delegate int GetAdapterDesc(nint self, out AdapterDesc desc);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] internal delegate int Duplicate(nint self, nint device, out nint duplication);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] internal delegate void GetDuplicationDesc(nint self, out DuplicationDesc desc);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] internal delegate int Acquire(nint self, uint timeout, out FrameInfo info, out nint resource);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] internal delegate int GetRects(nint self, uint bytes, nint buffer, out uint required);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] internal delegate int ReleaseFrame(nint self);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] internal delegate void GetTextureDesc(nint self, out TextureDesc desc);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] internal delegate int CreateTexture(nint self, in TextureDesc desc, nint initialData, out nint texture);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] internal delegate void CopyRegion(nint self, nint destination, uint destSub, uint x, uint y, uint z, nint source, uint sourceSub, in Box box);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] internal delegate int Map(nint self, nint resource, uint sub, uint type, uint flags, out Mapped mapped);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] internal delegate void Unmap(nint self, nint resource, uint sub);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] internal delegate void Flush(nint self);

    internal static T Method<T>(nint self, int slot) where T : Delegate
    {
        if (self == 0) throw new IOException("null DXGI/D3D11 interface");
        return Marshal.GetDelegateForFunctionPointer<T>(Marshal.ReadIntPtr(Marshal.ReadIntPtr(self), checked(slot * IntPtr.Size)));
    }
    internal static void Check(int hr, string operation)
    { if (hr < 0) throw new COMException(operation + " failed (0x" + unchecked((uint)hr).ToString("x8") + ")", hr); }
    internal static nint QI(nint self, Guid iid)
    {
        int hr = Method<Query>(self, 0)(self, in iid, out var value);
        if (hr < 0) { Release(ref value); Check(hr, "QueryInterface " + iid); }
        if (value == 0) throw new IOException("successful QueryInterface returned null");
        return value;
    }
    internal static void Release(ref nint self)
    { nint p = self; self = 0; if (p != 0) Method<Ref>(p, 2)(p); }
}
