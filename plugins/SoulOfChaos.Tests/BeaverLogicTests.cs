using System.Collections.Generic;
using SoulOfChaos.Core;
using Xunit;

namespace SoulOfChaos.Tests;

public class BeaverLogicTests
{
    // visits.json "beavers" as scripts/soc_beavers.py writes it
    private static readonly BeaverRooms Rooms = new(
        26, new[] { (10, 16, 22, 19), (31, 17, 43, 19) }, new[] { 10, 43 }, new[] { (26, 35), (28, 35) }, 10);

    public static IEnumerable<object[]> Walks() => new[]
    {
        // seen in Dawn of Souls
        new object[] { 33, 29, BeaverRooms.Right, 0, new[] { 43, 29, 43, 17, 31, 17 } },
        new object[] { 28, 31, BeaverRooms.Left, 0, new[] { 10, 31, 10, 16, 22, 16 } },
        new object[] { 24, 33, BeaverRooms.Left, 1, new[] { 10, 33, 10, 16, 21, 16 } },
        new object[] { 14, 18, BeaverRooms.Out, 0, new[] { 10, 18, 10, 35, 26, 35 } },
        new object[] { 33, 18, BeaverRooms.Out, 0, new[] { 43, 18, 43, 35, 28, 35 } },
        // read in 0x81: the eleventh beaver in a room starts the next row
        new object[] { 20, 30, BeaverRooms.Right, 10, new[] { 43, 30, 43, 18, 31, 18 } },
    };

    [Theory]
    [MemberData(nameof(Walks))]
    public void A_beaver_walks_0x81s_three_legs(int x, int y, int mode, int n, int[] cells)
    {
        var path = Rooms.Path((x, y), mode, n);
        Assert.Equal(new List<(int, int)> { (cells[0], cells[1]), (cells[2], cells[3]), (cells[4], cells[5]) }, path);
    }

    [Fact]
    public void A_walk_takes_4_frames_a_cell_and_skips_an_empty_leg()
    {
        // Dawn of Souls: 4 frames a cell, seen along the row, up and down the column and into the right room.
        // 12 cells each: 48 frames
        var corners = new Queue<(int X, int Y)>(Rooms.Path((43, 29), BeaverRooms.Right, 0));
        var up = BeaverRooms.NextMove((43, 29), corners);
        Assert.Equal((43, 17), up!.Value.To);
        Assert.Equal(48 / 60f, up.Value.Seconds, 4);
        var across = BeaverRooms.NextMove((43, 17), corners);
        Assert.Equal((31, 17), across!.Value.To);
        Assert.Equal(48 / 60f, across.Value.Seconds, 4);
        Assert.Null(BeaverRooms.NextMove((31, 17), corners));
    }

    [Fact]
    public void A_leg_broken_off_is_taken_up_again_for_what_is_left_of_it()
    {
        var corners = new Queue<(int X, int Y)>(new[] { (43, 17), (31, 17) });
        BeaverRooms.NextMove((43, 29), corners);
        var again = BeaverRooms.NextMove((43, 25.5f), corners);
        Assert.Equal((43, 17), again!.Value.To);
        Assert.Equal(8.5f * 4 / 60, again.Value.Seconds, 4);
    }

    [Theory]
    [InlineData(0, 0, true)]
    [InlineData(167, 0, true)]
    [InlineData(-168, 0, false)]
    [InlineData(0, 97, true)]
    [InlineData(0, -98, false)]
    public void A_beaver_is_seen_while_any_of_it_is_in_the_frame(float dx, float dy, bool seen)
    {
        Assert.Equal(seen, BeaverRooms.InFrame(dx, dy, 320, 180, 16));
    }

    [Fact]
    public void Beavers_held_in_the_rooms_stand_on_the_slots_after_a_load()
    {
        var placed = Rooms.Restored(new Dictionary<int, int> { [7] = BeaverRooms.Left, [2] = BeaverRooms.Left, [5] = BeaverRooms.Right });
        Assert.Equal((22, 16), placed[2]);
        Assert.Equal((21, 16), placed[7]);
        Assert.Equal((31, 17), placed[5]);
        Assert.Equal(3, placed.Count);
    }
}
