using System;
using System.Collections.Generic;

namespace SoulOfChaos.Core;

/// <summary>
/// Where FF1 PR may push a person the party walks into. The game tries the four cells beside them and last lets
/// the two change places; Dawn of Souls pushes nobody, so nobody of its can end on ground that is shut to them.
/// The game passes over the party's own cell when it tries the four, so a shut way is given as that one.
/// Cells count down the map; <see cref="Ways"/> keeps the order the game tries its directions in.
/// </summary>
public static class PushLogic
{
    /// <summary>The directions to try in place of <paramref name="ways"/>, or none where nothing needs changing.</summary>
    public static (int X, int Y)[]? Ways(
        IReadOnlyList<(int X, int Y)> ways, (int X, int Y) at, (int X, int Y) party, Func<(int X, int Y), bool> shut)
    {
        var toParty = (party.X - at.X, party.Y - at.Y);
        var open = new (int X, int Y)[ways.Count];
        bool changed = false;
        for (int i = 0; i < ways.Count; i++)
        {
            bool closed = shut((at.X + ways[i].X, at.Y + ways[i].Y));
            open[i] = closed ? toParty : ways[i];
            changed |= closed;
        }
        return changed ? open : null;
    }
}
