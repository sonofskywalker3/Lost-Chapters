using System.Collections.Generic;
using System.Text;

namespace SoulOfChaos.Core;

/// <summary>Dawn of Souls' trial lines are printf templates: each "%s" takes the next name and each
/// "%d" the next number, in order.</summary>
public static class TrialText
{
    public static string Fill(string template, IReadOnlyList<(string Name, int Count)> items)
    {
        var sb = new StringBuilder();
        int next = 0;
        bool nameDone = false;
        for (int i = 0; i < template.Length; i++)
        {
            if (template[i] == '%' && i + 1 < template.Length && (template[i + 1] == 's' || template[i + 1] == 'd'))
            {
                if (next < items.Count)
                {
                    if (template[i + 1] == 's')
                    {
                        sb.Append(items[next].Name);
                        nameDone = true;
                    }
                    else
                    {
                        sb.Append(items[next].Count);
                        if (nameDone)
                        {
                            next++;
                            nameDone = false;
                        }
                    }
                }
                i++;
                continue;
            }
            sb.Append(template[i]);
        }
        return sb.ToString();
    }

    /// <summary>Each "%d" (or "%2d") takes the next number, in order (the beaver sage's R, then L).</summary>
    public static string Numbers(string template, params int[] numbers)
    {
        var sb = new StringBuilder();
        int next = 0;
        for (int i = 0; i < template.Length; i++)
        {
            if (template[i] == '%')
            {
                int j = i + 1;
                while (j < template.Length && char.IsDigit(template[j]))
                {
                    j++;
                }
                if (j < template.Length && template[j] == 'd' && next < numbers.Length)
                {
                    sb.Append(numbers[next++]);
                    i = j;
                    continue;
                }
            }
            sb.Append(template[i]);
        }
        return sb.ToString();
    }
    /// <summary>Bahamut's line about what is still owed: the template for the number of kinds left, filled with each
    /// kind still owed and its count. With none left (the quota met before the "met" flag caught up) it is his
    /// first line naming the quota, never a line of empty placeholders.</summary>
    public static string LeftLine(
        string left3, string left2, string left1, string ask,
        IReadOnlyList<(string Name, int Count)> quota, IReadOnlyList<int> left)
    {
        var items = new List<(string Name, int Count)>();
        for (int i = 0; i < quota.Count && i < left.Count; i++)
        {
            if (left[i] > 0)
            {
                items.Add((quota[i].Name, left[i]));
            }
        }
        string template = items.Count switch
        {
            0 => ask,
            1 => left1,
            2 => left2,
            _ => left3,
        };
        return Fill(template, items.Count == 0 ? quota : items);
    }

    private const string PageBreak = "<P>";

    /// <summary>A text with every line that holds a "%s"/"%d" placeholder taken out: the last resort when
    /// there is nothing to fill it with, so the player never sees a raw template. Lines end at a newline
    /// or at the message files' written "\n", whichever the text holds.</summary>
    public static string WithoutPlaceholders(string text)
    {
        string end = text.Contains("\\n") ? "\\n" : "\n";
        var kept = new List<string>();
        foreach (string line in text.Split(end))
        {
            if (!HasPlaceholder(line))
            {
                kept.Add(line);
            }
            else if (line.EndsWith(PageBreak) && kept.Count > 0 && !kept[^1].EndsWith(PageBreak))
            {
                kept[^1] += PageBreak; // the line goes, the end of its box stays
            }
        }
        return string.Join(end, kept);
    }

    public static bool HasPlaceholder(string text)
    {
        for (int i = 0; i + 1 < text.Length; i++)
        {
            if (text[i] != '%')
            {
                continue;
            }
            int j = i + 1;
            while (j < text.Length && char.IsDigit(text[j]))
            {
                j++;
            }
            if (j < text.Length && (text[j] == 's' || text[j] == 'd'))
            {
                return true;
            }
        }
        return false;
    }
}
