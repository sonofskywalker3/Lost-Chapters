using System;
using System.Collections.Generic;
using System.Linq;

namespace SoulOfChaos.Core;

/// <summary>A place's treasures as the map on the field shows them.</summary>
public readonly record struct TreasureCount(int Found, int Total);

/// <summary>
/// What the map on the field says of the four dungeons (the plugin's Places.cs puts it there), and what a save
/// remembers for it.
/// A chest's own treasure flag is only the current visit's: a new visit fills the chests again, and marks the
/// positions it lays no chest on as opened. So each chest has a second treasure flag, "opened once", which nothing
/// clears (scripts/soc_flags.py OPENED_FLAGS, visits.json <c>chest_opened_flags</c>). It is not written as a chest
/// opens: what the current visit has opened can be read from the save at any time (<see cref="OpenNow"/>), and is
/// written down when a visit is about to be replaced and when a save is loaded.
/// </summary>
public static class PlaceLogic
{
    /// <summary>Every chest of the dungeon over all its floors and layouts: each position a visit can lay a chest
    /// on, the bosses' chests, and those that run an event.</summary>
    public static IReadOnlySet<int> Chests(DungeonData d) =>
        d.Entries.SelectMany(p => p.ChestFlags).Where(f => f > 0).Concat(Fixed(d)).ToHashSet();

    /// <summary>The chests of the dungeon that <paramref name="visit"/>'s save shows to have been opened by the
    /// player: a boss's or an event's by its flag alone; the others when the visit is of this dungeon, laid the
    /// chest out, and its flag is set.</summary>
    public static IReadOnlySet<int> OpenNow(DungeonData d, VisitState? visit, Func<int, bool> isSet)
    {
        IEnumerable<int> laidOut = visit?.Dungeon == d.Index
            ? VisitLogic.ChestFlags(d, VisitLogic.Floors(d, visit.Seed)).Where(f => f.Value == VisitLogic.Closed).Select(f => f.Key)
            : Enumerable.Empty<int>();
        return laidOut.Concat(Fixed(d)).Where(isSet).ToHashSet();
    }

    /// <summary>How many of the dungeon's chests the player has ever opened, of how many there are.</summary>
    /// <param name="openedOnce">A chest's flag -> its second flag.</param>
    public static TreasureCount Treasures(
        DungeonData d, VisitState? visit, IReadOnlyDictionary<int, int> openedOnce, Func<int, bool> isSet)
    {
        IReadOnlySet<int> chests = Chests(d), now = OpenNow(d, visit, isSet);
        return new TreasureCount(
            chests.Count(c => now.Contains(c) || (openedOnce.TryGetValue(c, out int once) && isSet(once))),
            chests.Count
        );
    }

    /// <summary>The second flags to set now, before the visit or anything of it is replaced.</summary>
    public static List<int> ToRemember(
        IEnumerable<DungeonData> dungeons, VisitState? visit, IReadOnlyDictionary<int, int> openedOnce, Func<int, bool> isSet) =>
        dungeons.SelectMany(d => OpenNow(d, visit, isSet))
            .Where(openedOnce.ContainsKey)
            .Select(c => openedOnce[c])
            .Where(once => !isSet(once))
            .ToList();

    /// <summary>
    /// The dungeons a save shows the party to have been in, whatever their entrances' flags say (a save from before
    /// there were such flags). None when the visit's variable is 0: the first stairs in any of the four set it, and
    /// nothing sets it back. Else the visit's own, and each with a chest flag set: every roll sets those of the
    /// positions it lays no chest on, and only a roll or an opened chest sets one.
    /// </summary>
    public static List<DungeonData> BeenIn(IEnumerable<DungeonData> dungeons, VisitState? visit, Func<int, bool> isSet) =>
        visit == null
            ? new List<DungeonData>()
            : dungeons.Where(d => d.Index == visit.Dungeon || Chests(d).Any(isSet)).ToList();

    /// <summary>The rows (dungeon index -> gps_point id) to put on the map: those whose place the party has been
    /// to, but for any the map has already.</summary>
    public static List<KeyValuePair<int, int>> ToAdd(
        IReadOnlyDictionary<int, int> rows, IReadOnlySet<int> onTheMap, Func<int, bool> beenTo) =>
        rows.Where(r => !onTheMap.Contains(r.Value) && beenTo(r.Value)).OrderBy(r => r.Key).ToList();

    private static IEnumerable<int> Fixed(DungeonData d) =>
        (d.BossChests ?? Array.Empty<int>()).Concat((d.EventChests ?? Array.Empty<EventChest>()).Select(c => c.Flag));
}
