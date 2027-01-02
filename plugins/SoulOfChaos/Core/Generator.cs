using System;
using System.Collections.Generic;

namespace SoulOfChaos.Core;

/// <summary>One floor of a visit: its map, which of its start points the party arrives at, and which
/// chest positions hold a chest (bit n = position n).</summary>
public sealed record FloorRoll(int Map, int Start, int ChestMask);

/// <summary>A normal map a dungeon may put on any of its normal floors.</summary>
public sealed record PoolMap(int Map, int Starts, int Slots, IReadOnlyList<int>? ChestCounts);

/// <summary>What the generator needs of a dungeon (scripts/soc_build.py writes it).</summary>
public sealed record DungeonPlan(
    int Floors,
    IReadOnlyDictionary<int, int> BossFloors,
    IReadOnlyList<PoolMap> Pool,
    int AlternateMap,
    IReadOnlyList<int> Alternates,
    IReadOnlyDictionary<int, (int First, int Second)>? OrderSwaps = null
);

/// <summary>
/// Dawn of Souls' floor generator (routine 0x08064DDC, decoded in scripts/legacy/ff1/dungeons.py and
/// checked against the game's floor list): one shuffle orders the normal maps, boss maps keep their
/// floors; each normal floor rolls its start point and its chest positions.
/// </summary>
public static class Generator
{
    public const uint RngMultiplier = 0x6C078965;
    public const uint RngIncrement = 7;
    private const int ShuffleMultiplier = 13;
    private const int FloorShuffleModulus = 256;
    private const int ChestShuffleModulus = 16;
    private const int AlternateShift = 16;

    /// <summary>The game's random number generator: the next state, which is also the number.</summary>
    public static uint Next(ref uint state)
    {
        state = unchecked(state * RngMultiplier + RngIncrement);
        return state;
    }

    /// <summary>x = (x * 13 + seed) mod modulus from 0 visits every residue once; values 1..limit are kept,
    /// minus one, in the order met (at most <paramref name="wanted"/>).</summary>
    public static List<int> Shuffle(int seed, int modulus, int limit, int wanted = int.MaxValue)
    {
        var values = new List<int>();
        int x = 0;
        for (int i = 0; i < modulus && values.Count < wanted; i++)
        {
            x = (x * ShuffleMultiplier + seed) % modulus;
            if (x > 0 && x <= limit)
            {
                values.Add(x - 1);
            }
        }
        return values;
    }

    /// <summary>A visit's floors, floor 1 first, drawing numbers from <paramref name="random"/> in the
    /// game's order.</summary>
    public static List<FloorRoll> Roll(DungeonPlan dungeon, Func<uint> random)
    {
        int orderSeed = OrderMend.OrderSeed(random());
        var order = Shuffle(orderSeed, FloorShuffleModulus, dungeon.Pool.Count);
        if (dungeon.OrderSwaps != null && dungeon.OrderSwaps.TryGetValue(orderSeed, out var swapped))
        {
            OrderMend.Swap(order, dungeon.BossFloors, swapped);
        }
        var floors = new List<FloorRoll>();
        int used = 0;
        for (int index = 0; index < dungeon.Floors; index++)
        {
            if (dungeon.BossFloors.TryGetValue(index + 1, out int boss))
            {
                floors.Add(new FloorRoll(boss, 0, 0));
                continue;
            }
            PoolMap map = dungeon.Pool[order[used++]];
            int mapId = map.Map;
            if (mapId == dungeon.AlternateMap && dungeon.Alternates.Count > 0)
            {
                mapId = dungeon.Alternates[(int)((random() >> AlternateShift) % (uint)dungeon.Alternates.Count)];
            }
            int start = map.Starts > 0 ? (int)(random() % (uint)map.Starts) : 0;
            int mask = 0;
            int counted = map.ChestCounts != null && index < map.ChestCounts.Count ? map.ChestCounts[index] : 0;
            int wanted = Math.Min(counted, map.Slots);
            if (wanted > 0)
            {
                int seed = (int)(random() & (ChestShuffleModulus - 1)) | 1;
                foreach (int slot in Shuffle(seed, ChestShuffleModulus, map.Slots, wanted))
                {
                    mask |= 1 << slot;
                }
            }
            floors.Add(new FloorRoll(mapId, start, mask));
        }
        return floors;
    }
}
