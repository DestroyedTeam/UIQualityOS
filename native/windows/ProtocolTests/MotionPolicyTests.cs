internal static class MotionPolicyTests
{
    internal static int Run()
    {
        int checks = 0;
        void Check(bool condition) { if (!condition) throw new Exception("motion pacing policy regression"); checks++; }
        void Reject(Action action) { bool failed = false; try { action(); } catch (IOException) { failed = true; } Check(failed); }
        Check(MotionPolicy.FrameBudget(30, 1000) == 31);
        Check(MotionPolicy.FrameBudget(60, 5000) == 301);
        Check(MotionPolicy.FrameBudget(30, 1001) == 32);
        Check(MotionPolicy.DueTicks(60, 60, 10_000_000) == 10_000_000);
        Check(MotionPolicy.DueTicks(1, 60, 10_000_000) == 166667);
        Reject(() => MotionPolicy.FrameBudget(59, 1000));
        Reject(() => MotionPolicy.FrameBudget(60, 5001));
        Reject(() => MotionPolicy.FrameBudget(60, 999));
        Reject(() => MotionPolicy.DueTicks(-1, 60, 1000));
        Reject(() => MotionPolicy.DueTicks(0, 60, 0));
        Reject(() => MotionPolicy.CheckImageBudget(4097, 4096, 0));
        Reject(() => MotionPolicy.CheckImageBudget(1, 1, MotionPolicy.MaxOutputBytes + 1));
        Reject(() => MotionPolicy.CheckImageBudget(0, 1, 0));
        MotionPolicy.CheckImageBudget(1920, 1080, MotionPolicy.MaxOutputBytes); checks++;
        return checks;
    }
}
