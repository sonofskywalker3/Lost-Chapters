using System;

namespace SoulOfChaos.Core;

/// <summary>A text's box in a row: its left edge and its width, in the menu's own units.</summary>
public readonly record struct Box(float X, float Width);

/// <summary>"found / total" of a place's treasures in the map's list: the three texts and the label before them.</summary>
public readonly record struct NumberRow(Box Label, Box Found, Box Separator, Box Total);

/// <summary>
/// Room for a place's treasures where a number has three digits. The game's boxes hold two (54 wide, read in
/// FF1 PR 1.2.1.0's key_gps bundle) and wrap the text, so Whisperwind Cove's 141 was shown as 14. The row keeps its
/// right edge and grows to the left, a digit at a time, and is as it was again for the next place.
/// </summary>
public static class NumberRoom
{
    private const float Digit = 27f;
    private const int GameDigits = 2;

    /// <param name="stacked">The row lays its texts out by itself, one after the other (the touch menu): only widths
    /// count, and the label gives what the numbers take.</param>
    public static NumberRow Fit(NumberRow row, string found, string total, bool stacked)
    {
        float totalMore = More(row.Total, total), foundMore = More(row.Found, found);
        if (stacked)
        {
            return new NumberRow(
                row.Label with { Width = row.Label.Width - totalMore - foundMore },
                row.Found with { Width = row.Found.Width + foundMore },
                row.Separator,
                row.Total with { Width = row.Total.Width + totalMore }
            );
        }
        return new NumberRow(
            row.Label,
            new Box(row.Found.X - totalMore - foundMore, row.Found.Width + foundMore),
            row.Separator with { X = row.Separator.X - totalMore },
            new Box(row.Total.X - totalMore, row.Total.Width + totalMore)
        );
    }

    /// <summary>What the box lacks for its text, or has too much (below 0), in whole digits.</summary>
    private static float More(Box box, string text) =>
        (Math.Max(text.Length, GameDigits) - (int)Math.Round(box.Width / Digit)) * Digit;
}
