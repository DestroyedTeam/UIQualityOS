using System.Runtime.InteropServices;
using System.Text.Json.Nodes;

internal static class SystemColorFacts
{
    [DllImport("user32.dll")] static extern uint GetSysColor(int index);
    [DllImport("user32.dll")] static extern nint GetSysColorBrush(int index);
    internal static string Hex(uint rgb) => $"#{rgb & 255:x2}{(rgb >> 8) & 255:x2}{(rgb >> 16) & 255:x2}";
    internal static JsonObject Read()
    {
        var colors = new JsonObject();
        foreach (var (name, index) in new[] { ("window", 5), ("window_text", 8), ("highlight", 13), ("highlight_text", 14), ("button_face", 15), ("button_text", 18), ("gray_text", 17), ("hotlight", 26) })
        {
            // The OS owns the brush. Never delete or use it to paint anything.
            // Zero COLORREF is valid black; the brush API checks support.
            colors[name] = GetSysColorBrush(index) == 0 ? null : Hex(GetSysColor(index));
        }
        return colors;
    }
}
