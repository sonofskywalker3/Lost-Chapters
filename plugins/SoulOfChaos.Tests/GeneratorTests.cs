using System.Collections.Generic;
using System.Linq;
using SoulOfChaos.Core;
using Xunit;

namespace SoulOfChaos.Tests;

public class GeneratorTests
{
    [Fact]
    public void ShuffleMatchesThePythonDecoder()
    {
        // values from scripts/legacy/ff1/dungeons.shuffle
        Assert.Equal(new[] { 0, 1, 2, 3 }, Generator.Shuffle(1, 256, 4));
        Assert.Equal(new[] { 2, 7, 0, 15, 1, 5, 3, 10, 6, 12, 4, 13, 8, 11, 14, 16, 9 }, Generator.Shuffle(3, 256, 17));
        Assert.Equal(new[] { 4, 5 }, Generator.Shuffle(5, 16, 6, 2));
    }

    [Fact]
    public void AVisitUsesEveryNormalMapOnceAndKeepsBossFloors()
    {
        var pool = Enumerable.Range(0, 4)
            .Select(i => new PoolMap(100 + i, 3, 4, new[] { 2, 2, 2, 2, 2 }))
            .ToList();
        var dungeon = new DungeonPlan(5, new Dictionary<int, int> { [5] = 900 }, pool, -1, new List<int>());
        uint state = 12345;
        var floors = Generator.Roll(dungeon, () => Generator.Next(ref state));
        Assert.Equal(900, floors[4].Map);
        Assert.Equal(new[] { 100, 101, 102, 103 }, floors.Take(4).Select(f => f.Map).OrderBy(m => m));
        Assert.All(floors.Take(4), f => Assert.InRange(f.Start, 0, 2));
        // two chests a floor, on two of the four positions
        Assert.All(floors.Take(4), f => Assert.Equal(2, System.Numerics.BitOperations.PopCount((uint)f.ChestMask)));
    }

    [Fact]
    public void TheAlternateMapIsReplacedByOneOfItsStandIns()
    {
        var pool = new List<PoolMap> { new(95, 1, 0, null) };
        var dungeon = new DungeonPlan(1, new Dictionary<int, int>(), pool, 95, new[] { 95, 210, 211 });
        var numbers = new Queue<uint>(new uint[] { 1, 0x0002_0000, 0 }); // order, alternate (2 << 16), start
        var floors = Generator.Roll(dungeon, () => numbers.Dequeue());
        Assert.Equal(211, floors[0].Map);
    }

    // six floors, a boss on B3; the order drawn with 3 changes the maps of B2 and B5
    private static DungeonData Mended() => new(
        0,
        "Cove",
        900,
        6,
        new Dictionary<int, int> { [3] = 915 },
        Enumerable.Range(0, 5).Select(i => new PoolEntry(100 + i, new[] { 1 }, 0, new int[0], new int[0])).ToList(),
        new List<IReadOnlyList<int[]?>>(),
        new int[0],
        OrderSwaps: new Dictionary<int, (int First, int Second)> { [3] = (2, 5) }
    );

    [Fact]
    public void AMendedOrderChangesTwoFloorsOnlyInAVisitBegunWithTheMend()
    {
        var d = Mended();
        uint old = Enumerable.Range(0, 256).Select(i => 0x1234_5600u + (uint)i).First(s =>
        {
            uint state = s;
            return OrderMend.OrderSeed(Generator.Next(ref state)) == 3;
        });
        var before = VisitLogic.Floors(d, old).Select(f => f.Map).ToList();
        Assert.Equal(before, VisitLogic.Floors(d with { OrderSwaps = null }, old).Select(f => f.Map));

        uint mended = OrderMend.NewVisit(d, old);
        var after = VisitLogic.Floors(d, mended).Select(f => f.Map).ToList();
        Assert.Equal(new[] { before[0], before[4], 915, before[3], before[1], before[5] }, after);
        Assert.Equal(mended, OrderMend.NewVisit(d, mended));
    }

    [Fact]
    public void AVisitInAnyOtherOrderKeepsItsSeed()
    {
        var d = Mended();
        int kept = Enumerable.Range(0, 256).Count(i => OrderMend.NewVisit(d, 0x1234_5600u + (uint)i) == 0x1234_5600u + (uint)i);
        Assert.Equal(254, kept); // two of 256 low bytes give each order
    }
}
