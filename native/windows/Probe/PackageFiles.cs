internal static class PackageFiles
{
    // Never recurse through unlisted junctions/symlinks while checking a build.
    // This is a bounded diagnostic inventory, not a memory-integrity attestor.
    internal static HashSet<string> List(string root, int budget = 100000)
    {
        if (budget < 1) throw new IOException("invalid package inventory budget");
        root = Path.GetFullPath(root);
        var pending = new Stack<string>(); pending.Push(root);
        var files = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        int entries = 0;
        while (pending.Count != 0)
        {
            var directory = pending.Pop();
            if ((File.GetAttributes(directory) & FileAttributes.ReparsePoint) != 0) throw new IOException("package contains reparse directory");
            foreach (var path in Directory.EnumerateFileSystemEntries(directory))
            {
                if (++entries > budget) throw new IOException("package inventory budget exceeded");
                var attributes = File.GetAttributes(path);
                if ((attributes & FileAttributes.ReparsePoint) != 0) throw new IOException("package contains reparse entry");
                if ((attributes & FileAttributes.Directory) != 0) pending.Push(path);
                else if (!files.Add(Path.GetRelativePath(root, path).Replace('\\', '/'))) throw new IOException("package has duplicate/case-alias paths");
            }
        }
        return files;
    }
}
