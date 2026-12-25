using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;

namespace SoulOfChaos.Core;

/// <summary>
/// The one file a player sends when something is wrong. It holds this launch and the two
/// before it, so starting the game again does not lose the launch that went wrong. Every line is on disk at once,
/// so it is there after a crash. A launch may write only so much; what is kept back for problems cannot be used up
/// by ordinary lines.
/// </summary>
public sealed class PlayerLog
{
    public const string FileName = "SoulOfChaos-log.txt";
    public const string LaunchMark = "===== Soul of Chaos log";
    public const int KeptLaunches = 3;
    public const int LaunchBytes = 256 * 1024;
    public const int ProblemBytes = 128 * 1024; // more, for problems only
    public const int LongestEntry = 4000;
    // no file of ours is larger: anything else under this name is not read back
    private const long LargestFile = (KeptLaunches + 1L) * (LaunchBytes + ProblemBytes);
    private const string Cut = " [...]";

    private readonly object gate = new();
    private readonly Func<string, string> clean;
    private readonly Func<DateTime> now;
    private Stream? stream;
    private int written;
    private bool full;

    private PlayerLog(Stream stream, Func<string, string> clean, Func<DateTime> now)
    {
        this.stream = stream;
        this.clean = clean;
        this.now = now;
    }

    /// <summary>Opens the file in <paramref name="folder"/> for a new launch.</summary>
    /// <exception cref="IOException">The file cannot be written (as with <see cref="UnauthorizedAccessException"/>).</exception>
    public static PlayerLog Open(string folder, Func<string, string> clean, Func<DateTime> now)
    {
        string path = Path.Combine(folder, FileName);
        string earlier = Earlier(path);
        var stream = new FileStream(path, FileMode.Create, FileAccess.Write, FileShare.ReadWrite);
        var log = new PlayerLog(stream, clean, now);
        log.Put(clean(earlier)); // it may have been written with another name to hide, or not by this mod
        log.Put($"{LaunchMark}, {now():yyyy-MM-dd HH:mm} ====={Environment.NewLine}");
        log.written = 0;
        return log;
    }

    /// <summary>The launches kept from the file as it is, each from its own first line on.</summary>
    private static string Earlier(string path)
    {
        var file = new FileInfo(path);
        if (!file.Exists || file.Length > LargestFile)
        {
            return "";
        }
        string text = File.ReadAllText(path);
        var starts = new List<int>();
        for (int at = text.IndexOf(LaunchMark, StringComparison.Ordinal); at >= 0; at = text.IndexOf(LaunchMark, at + 1, StringComparison.Ordinal))
        {
            if (at == 0 || text[at - 1] == '\n')
            {
                starts.Add(at);
            }
        }
        return starts.Count == 0 ? "" : text[starts[Math.Max(0, starts.Count - (KeptLaunches - 1))]..];
    }

    /// <summary>One line of the start report, or of what happens in play.</summary>
    public void Line(string text) => Write(text, LaunchBytes);

    public void Problem(string text) => Write("PROBLEM " + text, LaunchBytes + ProblemBytes);

    private void Write(string text, int limit)
    {
        lock (gate)
        {
            if (stream == null)
            {
                return;
            }
            // cleaned before it is cut: half a name would not be known
            string line = clean(text).TrimEnd().Replace("\r", "").Replace("\n", Environment.NewLine + "    ");
            line = line.Length > LongestEntry ? line[..LongestEntry] + Cut : line;
            line = $"{now():HH:mm:ss} {line}{Environment.NewLine}";
            if (written + Encoding.UTF8.GetByteCount(line) <= limit)
            {
                Put(line);
            }
            else if (!full)
            {
                full = true;
                Put($"{now():HH:mm:ss} (this launch's log is full: only problems from here on){Environment.NewLine}");
            }
        }
    }

    private void Put(string text)
    {
        byte[] bytes = Encoding.UTF8.GetBytes(text);
        try
        {
            stream!.Write(bytes, 0, bytes.Length);
            stream.Flush();
            written += bytes.Length;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            Close(); // a full disk: the game goes on without this log
        }
    }

    public void Close()
    {
        lock (gate)
        {
            stream?.Dispose();
            stream = null;
        }
    }
}

/// <summary>
/// Which lines are worth their place: lines that differ only in their numbers are one kind. An ordinary kind is
/// written a few times on each map; a problem a few times a launch, then when it has happened 10, 100, 1000 times.
/// </summary>
public sealed class LineLimiter
{
    public const int Each = 5;
    private const int MostKinds = 2000, KindLength = 160;
    private const string Rest = "(others)";

    private readonly object gate = new();
    private readonly Dictionary<string, int> ordinary = new(StringComparer.Ordinal), problems = new(StringComparer.Ordinal);

    /// <summary>The ordinary kinds are counted afresh: another map.</summary>
    public void NewMap()
    {
        lock (gate)
        {
            ordinary.Clear();
        }
    }

    /// <summary>The line to write, or null when enough of its kind are written.</summary>
    public string? Take(string text, bool problem)
    {
        lock (gate)
        {
            int count = Count(problem ? problems : ordinary, Kind(text));
            if (count < Each)
            {
                return text;
            }
            if (count == Each)
            {
                return $"{text} (more of these are left out)";
            }
            return problem && IsPowerOfTen(count) ? $"{text} ({count} times so far)" : null;
        }
    }

    private static int Count(Dictionary<string, int> counts, string kind)
    {
        kind = counts.Count >= MostKinds && !counts.ContainsKey(kind) ? Rest : kind;
        counts.TryGetValue(kind, out int count);
        return counts[kind] = count + 1;
    }

    private static string Kind(string text)
    {
        int end = text.IndexOf('\n');
        IEnumerable<char> first = end < 0 ? text : text[..end];
        return new string(first.Take(KindLength).Where(c => !char.IsDigit(c)).ToArray());
    }

    private static bool IsPowerOfTen(int n)
    {
        while (n % 10 == 0)
        {
            n /= 10;
        }
        return n == 1;
    }
}
