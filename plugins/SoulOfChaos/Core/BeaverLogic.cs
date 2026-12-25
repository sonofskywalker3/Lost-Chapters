using System;
using System.Collections.Generic;
using System.Linq;

namespace SoulOfChaos.Core;

/// <summary>Whisperwind 0xC8's beaver rooms as Dawn of Souls' 0x80 (0x08062084) and 0x81 (0x080621FC) place
/// them (read in the ROM, ends seen in the emulator). The numbers come
/// from visits.json "beavers" (scripts/soc_beavers.py); sides are 0 left, 1 right.</summary>
public sealed record BeaverRooms(
    int LeftMaxX, (int X1, int Y1, int X2, int Y2)[] Boxes, int[] Columns, (int X, int Y)[] OutEnds, int SlotsPerRow)
{
    public const int Left = 0, Right = 1, Out = 2;

    /// <summary>The side a cell is on: left when x &lt;= LeftMaxX (0x80 and 0x81 both test the tile x).</summary>
    public int SideOf((int X, int Y) cell) => cell.X <= LeftMaxX ? Left : Right;

    /// <summary>The cell 0x81 puts the n-th beaver led into a room on (n = those already there) once it is off
    /// the screen: rows of SlotsPerRow, from the right end on the left room and from the left end on the right
    /// room.</summary>
    public (int X, int Y) Slot(int side, int n)
    {
        var (x1, y1, x2, _) = Boxes[side];
        int col = n % SlotsPerRow, row = n / SlotsPerRow;
        return side == Left ? (x2 - col, y1 + row) : (x1 + col, y1 + row);
    }

    /// <summary>0x81's three legs from <paramref name="start"/>: along its row to the side's column, along the
    /// column, then across to a room's slot (mode Left or Right, <paramref name="n"/> already there) or, sent
    /// out (mode Out), to the side's place in the open. The original's last leg can run past
    /// that cell, through the wall, until the beaver is off the screen (a negative count read as unsigned);
    /// only then does it stand there. That is a bug, not copied.</summary>
    public List<(int X, int Y)> Path((int X, int Y) start, int mode, int n)
    {
        int side = mode == Out ? SideOf(start) : mode;
        int col = Columns[side];
        (int X, int Y) end = mode == Out ? OutEnds[side] : Slot(side, n);
        return new List<(int X, int Y)> { (col, start.Y), (col, end.Y), end };
    }

    /// <summary>Dawn of Souls walks a beaver at 4 frames a cell, 60 a second.</summary>
    public const float SecondsACell = 4 / 60f;

    /// <summary>Nearer than this to a cell's middle, the beaver stands on the cell.</summary>
    public const float OnCell = 0.01f;

    /// <summary>The next move of a walk from where the beaver stands (x, y in cells, not always whole): the
    /// corner to go to and the time for what is left of the way, for FF1 PR moves a sprite to a point in one
    /// fixed time however far it is. Corners it stands on are taken off <paramref name="corners"/>; a corner
    /// it has not reached stays, so a move the game broke off is taken up again. Null: the walk is done.</summary>
    public static ((int X, int Y) To, float Seconds)? NextMove((float X, float Y) at, Queue<(int X, int Y)> corners)
    {
        while (corners.Count > 0)
        {
            var to = corners.Peek();
            float cells = Math.Abs(to.X - at.X) + Math.Abs(to.Y - at.Y);
            if (cells > OnCell)
            {
                return (to, cells * SecondsACell);
            }
            corners.Dequeue();
        }
        return null;
    }

    /// <summary>Any of a sprite of <paramref name="size"/> shows in a frame of <paramref name="width"/> by
    /// <paramref name="height"/>; dx, dy are from the frame's middle to the sprite's. 0x81 ends a walk at once
    /// when the beaver is off the screen.</summary>
    public static bool InFrame(float dx, float dy, float width, float height, float size) =>
        Math.Abs(dx) < (width + size) / 2 && Math.Abs(dy) < (height + size) / 2;

    /// <summary>Where each beaver held in a room stands when the floor is loaded from a save (0x80's restore
    /// keeps the saved spot; FF1 PR keeps no NPC position in a save, so the slots in NPC order stand in):
    /// npc -> cell, for the beavers in <paramref name="rooms"/> (npc -> side).</summary>
    public Dictionary<int, (int X, int Y)> Restored(IReadOnlyDictionary<int, int> rooms)
    {
        var placed = new Dictionary<int, (int X, int Y)>();
        foreach (int side in new[] { Left, Right })
        {
            int n = 0;
            foreach (int npc in rooms.Where(r => r.Value == side).Select(r => r.Key).OrderBy(k => k))
            {
                placed[npc] = Slot(side, n++);
            }
        }
        return placed;
    }
}
