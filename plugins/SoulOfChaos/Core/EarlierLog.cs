using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;

namespace SoulOfChaos.Core;

/// <summary>Reads BepInEx's own log file, for the problems that came before anyone here could listen.</summary>
public static class EarlierLog
{
    // "[Error  : Magicite Loader] text"; the lines under it that do not start so belong to it
    private static readonly Regex Head = new(@"^\[(?<level>\w+)\s*:[^\]]*\] ", RegexOptions.CultureInvariant);
    private static readonly HashSet<string> Levels = new() { "Fatal", "Error" };
    private const int MostLines = 20000, MostLinesEach = 30;

    /// <summary>Its problems, each with the lines that belong to it.</summary>
    public static IEnumerable<string> Problems(TextReader log)
    {
        StringBuilder? problem = null;
        int lines = 0;
        for (int i = 0; i < MostLines && log.ReadLine() is { } line; i++)
        {
            Match head = Head.Match(line);
            if (!head.Success)
            {
                if (problem != null && line.Length > 0 && ++lines < MostLinesEach)
                {
                    problem.Append('\n').Append(line);
                }
                continue;
            }
            if (problem != null)
            {
                yield return problem.ToString();
            }
            problem = Levels.Contains(head.Groups["level"].Value) ? new StringBuilder(line) : null;
            lines = 0;
        }
        if (problem != null)
        {
            yield return problem.ToString();
        }
    }
}
