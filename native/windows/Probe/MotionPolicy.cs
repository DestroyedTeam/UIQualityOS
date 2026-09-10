internal static class MotionPolicy
{
    internal const long MaxOutputBytes = 128L * 1024 * 1024;
    internal static int FrameBudget(int fps, int durationMs)
    {
        if (fps is not (30 or 60) || durationMs < 1000 || durationMs > 5000)
            throw new IOException("motion budget requires 30/60 fps and 1000-5000 ms");
        // Include the first frame whose due time reaches the full requested
        // window, even for durations that are not exact frame multiples.
        return checked((durationMs * fps + 999) / 1000 + 1);
    }
    internal static long DueTicks(int index, int fps, long frequency)
    {
        if (index < 0 || fps is not (30 or 60) || frequency <= 0) throw new IOException("invalid monotonic pacing input");
        return checked((long)Math.Ceiling(index * (double)frequency / fps));
    }
    internal static void CheckImageBudget(int width, int height, long bytes)
    {
        if (width <= 0 || height <= 0 || (long)width * height > 16_777_216 || bytes < 0 || bytes > MaxOutputBytes)
            throw new IOException("motion image/output budget exceeded; images must not be resized to fit");
    }
}
