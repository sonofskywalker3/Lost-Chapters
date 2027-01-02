using System.Collections.Generic;
using SoulOfChaos.Core;
using Xunit;

namespace SoulOfChaos.Tests;

public class PushLogicTests
{
    private static readonly (int X, int Y)[] four = { (0, -1), (1, 0), (0, 1), (-1, 0) };

    [Fact]
    public void A_shut_way_becomes_the_party_s_own_cell()
    {
        var shut = new HashSet<(int, int)> { (5, 4), (6, 5) };
        (int, int)[]? ways = PushLogic.Ways(four, (5, 5), (4, 5), shut.Contains);
        Assert.Equal(new[] { (-1, 0), (-1, 0), (0, 1), (-1, 0) }, ways);
    }

    [Fact]
    public void Open_ground_all_round_is_left_to_the_game()
    {
        Assert.Null(PushLogic.Ways(four, (5, 5), (4, 5), _ => false));
    }
}
