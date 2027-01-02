using System;
using System.Collections.Generic;
using System.Linq;

namespace SoulOfChaos.Core;

/// <summary>A normal map of a dungeon as the builder made it (visits.json): its PR map id (0: not
/// built), its start points as arrival point ids, a treasure flag per chest position, and per
/// position the tiles under its chest (gids, one per animated layer) to show when no chest is
/// rolled there.</summary>
public sealed record PoolEntry(
    int Map,
    IReadOnlyList<int> Starts,
    int Slots,
    IReadOnlyList<int> ChestFlags,
    IReadOnlyList<int> ChestCounts,
    IReadOnlyList<IReadOnlyList<int>>? ChestFloors = null
);

/// <summary>A chest that runs an event: its map and treasure flag, the only task stage it stands in,
/// and the tiles under it, shown in the other stages.</summary>
public sealed record EventChest(int Map, int Flag, int Stage, IReadOnlyList<int> Floor);

/// <summary>A dungeon as the builder made it (visits.json).</summary>
public sealed record DungeonData(
    int Index,
    string Name,
    int Entrance,
    int Floors,
    IReadOnlyDictionary<int, int> BossFloors,
    IReadOnlyList<PoolEntry> Pool,
    IReadOnlyList<IReadOnlyList<int[]?>> Contents,
    IReadOnlyList<int> BossFlags,
    int AlternateMap = -1,
    IReadOnlyList<int>? Alternates = null,
    IReadOnlyList<PoolEntry>? AlternateEntries = null,
    IReadOnlyList<EventChest>? EventChests = null,
    IReadOnlyList<int>? BossChests = null,
    int VisitedFlag = 0,
    IReadOnlyDictionary<int, (int First, int Second)>? OrderSwaps = null
)
{
    /// <summary>Every map a visit can land on: the pool (in the order the generator shuffles it) and
    /// the maps that stand in for <see cref="AlternateMap"/> (Hellfire's 0xD2/0xD3), which are not
    /// shuffled themselves.</summary>
    public IEnumerable<PoolEntry> Entries => Pool.Concat(AlternateEntries ?? new List<PoolEntry>());
}

/// <summary>A visit's state, kept in the save: the dungeon, the floor the party is on (0 = B1) and the
/// seed the visit's floors are rolled from.</summary>
public sealed record VisitState(int Dungeon, int Floor, uint Seed);

/// <summary>What a visit means for maps, arrival points and chests (the plugin applies it).</summary>
public static class VisitLogic
{
    public const int Opened = 1;
    public const int Closed = 0;

    public static DungeonPlan PlanOf(DungeonData d) => new(
        d.Floors,
        d.BossFloors,
        d.Pool.Select(p => new PoolMap(p.Map, p.Starts.Count, p.Slots, p.ChestCounts)).ToList(),
        d.AlternateMap,
        d.Alternates ?? new List<int>()
    );

    /// <summary>The visit's floors, from its seed through the game's random number generator.</summary>
    public static List<FloorRoll> Floors(DungeonData d, uint seed)
    {
        uint state = seed;
        DungeonPlan plan = PlanOf(d) with { OrderSwaps = OrderMend.For(d, seed) };
        return Generator.Roll(plan, () => Generator.Next(ref state));
    }

    /// <summary>The first floor from <paramref name="index"/> on whose map is built (a floor that rolled an
    /// unbuilt map is skipped, as the fixed build skipped it), or -1 past the last.</summary>
    public static int Built(IReadOnlyList<FloorRoll> floors, int index)
    {
        for (int i = index; i < floors.Count; i++)
        {
            if (floors[i].Map != 0)
            {
                return i;
            }
        }
        return -1;
    }

    /// <summary>The arrival point a floor's roll leads to: its rolled start point on a normal map; the stairs
    /// point (the first start) on a boss floor.</summary>
    public static int Arrival(DungeonData d, FloorRoll roll, int stairsPoint)
    {
        PoolEntry? entry = d.Entries.FirstOrDefault(p => p.Map == roll.Map && p.Map != 0);
        if (entry == null || entry.Starts.Count == 0)
        {
            return stairsPoint;
        }
        int start = entry.Starts[roll.Start % entry.Starts.Count];
        return start > 0 ? start : stairsPoint;
    }

    /// <summary>Every chest flag of the dungeon for a new visit: closed (full) on the rolled positions,
    /// opened (empty) on the others, as Dawn of Souls refills its chests on every roll.</summary>
    public static Dictionary<int, int> ChestFlags(DungeonData d, IReadOnlyList<FloorRoll> floors)
    {
        var flags = new Dictionary<int, int>();
        foreach (EventChest chest in d.EventChests ?? new List<EventChest>())
        {
            flags[chest.Flag] = Closed;  // a chest that runs an event is no rolled position
        }
        foreach (PoolEntry entry in d.Entries)
        {
            foreach (int flag in entry.ChestFlags.Where(f => f > 0))
            {
                flags[flag] = Opened;
            }
        }
        foreach (FloorRoll roll in floors.Where(r => r.Map != 0))
        {
            PoolEntry? entry = d.Entries.FirstOrDefault(p => p.Map == roll.Map);
            if (entry == null)
            {
                continue;
            }
            for (int slot = 0; slot < entry.ChestFlags.Count; slot++)
            {
                if (entry.ChestFlags[slot] > 0 && (roll.ChestMask & (1 << slot)) != 0)
                {
                    flags[entry.ChestFlags[slot]] = Closed;
                }
            }
        }
        return flags;
    }

    /// <summary>The chest positions on <paramref name="map"/> that this visit rolls no chest on (Dawn
    /// of Souls draws nothing there): treasure flag -> the tiles under the chest (empty where the
    /// builder drew no chest: a town-tiled floor's undrawn treasure spot).</summary>
    public static Dictionary<int, IReadOnlyList<int>> EmptySlots(DungeonData d, IReadOnlyList<FloorRoll> floors, int map)
    {
        var empty = new Dictionary<int, IReadOnlyList<int>>();
        PoolEntry? entry = d.Entries.FirstOrDefault(p => p.Map == map && map != 0);
        if (entry == null)
        {
            return empty;
        }
        Dictionary<int, int> flags = ChestFlags(d, floors);
        for (int slot = 0; slot < entry.ChestFlags.Count; slot++)
        {
            int flag = entry.ChestFlags[slot];
            if (flag > 0 && flags.TryGetValue(flag, out int v) && v == Opened)
            {
                empty[flag] = entry.ChestFloors != null && slot < entry.ChestFloors.Count
                    ? entry.ChestFloors[slot]
                    : new int[0];
            }
        }
        return empty;
    }

    /// <summary>The event chests of <paramref name="map"/> that do not stand in this task stage:
    /// treasure flag -> the tiles under the chest.</summary>
    public static Dictionary<int, IReadOnlyList<int>> AbsentEventChests(DungeonData d, int map, int stage) =>
        (d.EventChests ?? new List<EventChest>())
            .Where(c => c.Map == map && c.Stage != stage)
            .ToDictionary(c => c.Flag, c => c.Floor);

    /// <summary>What a chest holds this visit: entry i of the list of the floor its map landed on, i being
    /// the chest's position (content id, count), or null when the flag is not a chest position.</summary>
    public static int[]? Content(DungeonData d, IReadOnlyList<FloorRoll> floors, int flag)
    {
        foreach (PoolEntry entry in d.Entries)
        {
            int slot = IndexOf(entry.ChestFlags, flag);
            if (slot < 0)
            {
                continue;
            }
            for (int floor = 0; floor < floors.Count; floor++)
            {
                if (floors[floor].Map == entry.Map && floor < d.Contents.Count && slot < d.Contents[floor].Count)
                {
                    return d.Contents[floor][slot];
                }
            }
        }
        return null;
    }

    /// <summary>The text key of a floor's name (0 = B1), or of its name marked safe ("B5 (Safe)"), as
    /// scripts/soc_dungeon.py floor_key writes it.</summary>
    public static string FloorNameKey(int floor, bool safe = false) =>
        $"MSG_MAP_NAME_SOC_B{floor + 1:00}{(safe ? "_SAFE" : "")}";

    /// <summary>The text key of the name <paramref name="map"/> has in a visit: its floor's, marked where the
    /// map is safe; null on an entrance, which is no floor and keeps the name the builder wrote.</summary>
    public static string? NameKey(DungeonData d, VisitState visit, int map, ICollection<int> entrances, ICollection<int> safe) =>
        entrances.Contains(map) ? null : FloorNameKey(NamedFloor(d, visit, map), safe.Contains(map));

    /// <summary>The floor a map is named by: its own place in the visit; on a map the visit has no floor for (a
    /// side map: a shop, an inn, a house) the floor the party is on, as Dawn of Souls names every map past
    /// 0x7B by its floor counter (ROM 0x08065400).</summary>
    public static int NamedFloor(DungeonData d, VisitState visit, int map)
    {
        int floor = Floors(d, visit.Seed).FindIndex(f => f.Map == map);
        return floor >= 0 ? floor : visit.Floor;
    }

    /// <summary>What a seed's floor 0 has other than the floor 0 the game rolled ("map", "start", "mask"):
    /// a seed set by command after the roll keeps the floor drawn from the roll but takes its chests from the
    /// seed, a state no player has (seed 692 set while standing on 927). Empty when they match.</summary>
    public static IReadOnlyList<string> Floor0Differences(FloorRoll rolled, FloorRoll seeded)
    {
        var differ = new List<string>();
        if (rolled.Map != seeded.Map)
        {
            differ.Add("map");
        }
        if (rolled.Start != seeded.Start)
        {
            differ.Add("start");
        }
        if (rolled.ChestMask != seeded.ChestMask)
        {
            differ.Add("mask");
        }
        return differ;
    }

    /// <summary>Dawn of Souls' tier for a floor: floors 1-10 tier 0, 11-20 tier 1... (floor index / 10).</summary>
    public static int Tier(int floor, int floorsPerTier, int tiers) =>
        System.Math.Min(floor / floorsPerTier, tiers - 1);

    /// <summary>The party a roll in [0, total weight) lands on, from [party, weight] pairs; 0 if none.</summary>
    public static int Pick(IReadOnlyList<int[]> weighted, int roll)
    {
        foreach (int[] pw in weighted)
        {
            if (roll < pw[1])
            {
                return pw[0];
            }
            roll -= pw[1];
        }
        return 0;
    }

    public static int TotalWeight(IReadOnlyList<int[]> weighted) => weighted.Sum(pw => pw[1]);

    private static int IndexOf(IReadOnlyList<int> list, int value)
    {
        for (int i = 0; i < list.Count; i++)
        {
            if (list[i] == value)
            {
                return i;
            }
        }
        return -1;
    }

    /// <summary>A shop that sells by depth: the group for floor <paramref name="floor"/> (0 = B1), ten floors
    /// (<paramref name="floorsEach"/>) a group, the last group past the end (Dawn of Souls' 40 + counter / 10).</summary>
    public static int DepthGroup(IReadOnlyList<int> groups, int floorsEach, int floor) =>
        groups[Math.Min(Math.Max(floor, 0) / Math.Max(floorsEach, 1), groups.Count - 1)];
}
