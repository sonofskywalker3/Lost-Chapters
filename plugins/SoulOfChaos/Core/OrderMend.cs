using System.Collections.Generic;

namespace SoulOfChaos.Core;

/// <summary>
/// A mend of Dawn of Souls' floor order. The original has 128 orders of a dungeon's normal maps, and
/// in none of them does Whisperwind Cove's only map with ten chest positions land on B18 or B33: what those two
/// floors hold in chests 7 to 10, the Angel's Ring among it, can never be met. In a few of the orders two floors
/// change maps (visits.json "order_swaps", chosen in scripts/soc_mends.py); every other order is the original's.
///
/// <para>A visit is kept in the save as its seed alone, and one begun before the mend must keep the floors it was
/// begun with. So a new visit's seed is marked in its upper half, and only a marked one is mended. The order is drawn
/// from the seed's low byte (the generator's low bits depend on its low bits alone), so the mark never changes which
/// order that is.</para>
/// </summary>
public static class OrderMend
{
    public const uint Mark = 0xA66A_0000;
    private const uint MarkBits = 0xFFFF_0000;

    /// <summary>The number the shuffle is started with, from the first number drawn.</summary>
    public static int OrderSeed(uint drawn) => (int)(drawn & 0xFF) | 1;

    /// <summary>The seed a new visit is kept under: marked when its order is one that is mended.</summary>
    public static uint NewVisit(DungeonData d, uint seed)
    {
        uint state = seed;
        return d.OrderSwaps != null && d.OrderSwaps.ContainsKey(OrderSeed(Generator.Next(ref state)))
            ? (seed & ~MarkBits) | Mark
            : seed;
    }

    /// <summary>The swaps that hold for a visit kept under <paramref name="seed"/>; null for one begun without them.</summary>
    public static IReadOnlyDictionary<int, (int First, int Second)>? For(DungeonData d, uint seed) =>
        (seed & MarkBits) == Mark ? d.OrderSwaps : null;

    /// <summary>Lets two normal floors (B1 = 1) change maps in <paramref name="order"/>, which lists the pool's places
    /// floor by floor with the boss floors left out.</summary>
    public static void Swap(List<int> order, IReadOnlyDictionary<int, int> bossFloors, (int First, int Second) floors)
    {
        int first = Place(bossFloors, floors.First), second = Place(bossFloors, floors.Second);
        (order[first], order[second]) = (order[second], order[first]);
    }

    private static int Place(IReadOnlyDictionary<int, int> bossFloors, int floor)
    {
        int place = floor - 1;
        foreach (int boss in bossFloors.Keys)
        {
            if (boss < floor)
            {
                place--;
            }
        }
        return place;
    }
}
