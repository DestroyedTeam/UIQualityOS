using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;

internal static class StandardLaunch
{
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct Startup
    {
        public int cb; public string? reserved, desktop, title; public int x, y, xsize, ysize, xchars, ychars, fill, flags;
        public short show, bytes; public nint reserved2, input, output, error;
    }
    [StructLayout(LayoutKind.Sequential)] struct ProcessInfo { public nint process, thread; public uint pid, tid; }
    [DllImport("user32.dll")] static extern nint GetShellWindow();
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(nint window, out uint pid);
    [DllImport("kernel32.dll")] static extern nint OpenProcess(uint access, bool inherit, uint pid);
    [DllImport("advapi32.dll", SetLastError = true)] static extern bool OpenProcessToken(nint process, uint access, out nint token);
    [DllImport("advapi32.dll", SetLastError = true)] static extern bool DuplicateTokenEx(nint token, uint access, nint attrs, int level, int type, out nint duplicate);
    [DllImport("advapi32.dll", SetLastError = true)] static extern bool GetTokenInformation(nint token, int infoClass, out int result, int size, out int length);
    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)] static extern bool CreateProcessWithTokenW(nint token, uint logon, string app, StringBuilder command, uint flags, nint env, string cwd, ref Startup startup, out ProcessInfo process);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(nint handle);
    internal static Process Launch(string exe, string cwd)
    {
        GetWindowThreadProcessId(GetShellWindow(), out var pid); if (pid == 0) throw new IOException("interactive standard-user shell required");
        nint shell = 0, token = 0, duplicate = 0;
        try
        {
            shell = OpenProcess(0x1000, false, pid); if (shell == 0 || !OpenProcessToken(shell, 0xA, out token)) throw new IOException("cannot obtain shell token");
            if (!GetTokenInformation(token, 20, out var elevated, 4, out _) || elevated != 0) throw new IOException("refuse to launch product with an elevated token");
            if (!DuplicateTokenEx(token, 0x02000000, 0, 2, 1, out duplicate)) throw new IOException("cannot duplicate standard user token");
            var start = new Startup { cb = Marshal.SizeOf<Startup>(), desktop = "winsta0\\default" };
            // NULL environment asks Windows for the token user's environment,
            // rather than inheriting the authority agent's profiler variables.
            if (!CreateProcessWithTokenW(duplicate, 1, exe, new StringBuilder("\"" + exe + "\""), 0, 0, cwd, ref start, out var info))
                throw new IOException("standard-user launch failed, WinError=" + Marshal.GetLastWin32Error());
            try { return Process.GetProcessById((int)info.pid); } finally { CloseHandle(info.thread); CloseHandle(info.process); }
        }
        finally { if (duplicate != 0) CloseHandle(duplicate); if (token != 0) CloseHandle(token); if (shell != 0) CloseHandle(shell); }
    }
}
