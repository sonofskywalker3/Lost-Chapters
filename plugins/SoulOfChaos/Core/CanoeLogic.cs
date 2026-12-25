namespace SoulOfChaos.Core;

/// <summary>One canoe floor from visits.json "canoe_floors": its width and one character a cell ('c' a
/// canoe cell, '.' on foot), row by row.</summary>
public sealed record CanoeFloor(int Width, string Cells)
{
    public const char CanoeCell = 'c';

    public bool IsCanoeCell((int X, int Y) cell)
    {
        int i = cell.Y * Width + cell.X;
        return cell.X >= 0 && cell.X < Width && cell.Y >= 0 && i < Cells.Length && Cells[i] == CanoeCell;
    }

    /// <summary>
    /// Whether the original draws the party in the canoe: at map set-up (0x0805A0A0) by the cell it
    /// stands on, and in a step from <paramref name="from"/> to <paramref name="to"/> only when both are canoe cells.
    /// It walks onto the water on foot and is in the canoe once the step ends (0x080568CC); stepping off, it is on
    /// foot from the step's first frame (0x08057B0C-0x08057BC8; filmed frame by frame on 0xAE). Standing: the same
    /// cell twice. No canoe-owned test, no song, the floor's own edges.
    /// </summary>
    public bool InCanoe((int X, int Y) from, (int X, int Y) to) => IsCanoeCell(from) && IsCanoeCell(to);
}

/// <summary>The canoe's pace: FF1 PR's own on foot, never the dash's (FieldPlayer's table of paces, rva 0x10881f0).</summary>
internal static class CanoePace
{
    internal const float Walk = 1.2f;

    /// <summary>How long a step begun at a pace takes at walking pace.</summary>
    internal static float StepTime(float time, float pace) => pace > Walk ? time * pace / Walk : time;
}
