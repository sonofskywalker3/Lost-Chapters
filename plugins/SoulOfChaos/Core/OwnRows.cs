using System.Collections.Generic;
using System.Linq;

namespace SoulOfChaos.Core;

/// <summary>Which rows of the game's tables are this mod's: its block of ids (scripts/soc_ids.py).</summary>
public static class OwnRows
{
    public const int First = 20000, Last = 23999;

    public static bool IsOwn(int id) => id is >= First and <= Last;

    /// <summary>Whether an entry of the bestiary is only this mod's: all of its picture_book rows are. An entry
    /// with a row of the game's, or of another mod's, is not.</summary>
    public static bool IsOwnEntry(IReadOnlyCollection<int> pictureBookIds) =>
        pictureBookIds.Count > 0 && pictureBookIds.All(IsOwn);

    /// <summary>How many of the fallen monsters are copies of each base monster (monster_copies.json).</summary>
    public static Dictionary<int, int> CopiesByBase(IEnumerable<int> fallen, IReadOnlyDictionary<int, int> copies) =>
        fallen.Where(copies.ContainsKey).GroupBy(id => copies[id]).ToDictionary(g => g.Key, g => g.Count());
}
