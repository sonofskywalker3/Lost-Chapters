using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;

namespace SoulOfChaos.Core;

/// <summary>
/// A sprite pack may bring its own copy of the monsters' table, for the places of its pictures. That
/// copy is of the build it was made with, and the groups of weaknesses and ailments the monsters name in it are numbered
/// anew by every build: one of an older build names others' groups, or one there is none of. Those numbers alone are
/// put right; where the pack puts a hand or a picture stays the pack's.
/// </summary>
public static class PackGroups
{
    private const string GroupsFile = "groups.json";

    /// <summary>Puts right, in the rows Magicite has merged, the groups of the mod's own range that are not the
    /// build's. Returns how many monsters had one.</summary>
    /// <param name="header">The table's first line.</param>
    /// <param name="rows">Id -> the rest of the row, as Magicite keeps them.</param>
    public static int PutRight(string modFolder, string header, IDictionary rows)
    {
        string file = Path.Combine(modFolder, PackPictures.Folder, GroupsFile);
        if (!File.Exists(file))
        {
            return 0;
        }
        using JsonDocument doc = JsonDocument.Parse(File.ReadAllText(file));
        int first = doc.RootElement.GetProperty("first").GetInt32();
        string[] names = header.Split(',');
        int[] columns = doc.RootElement.GetProperty("columns").EnumerateArray()
            .Select(c => System.Array.IndexOf(names, c.GetString()) - 1) // the id is not in the rest of the row
            .ToArray();
        if (columns.Any(c => c < 0))
        {
            return 0;
        }
        var right = new Dictionary<string, string>();
        foreach (JsonProperty monster in doc.RootElement.GetProperty("monsters").EnumerateObject())
        {
            if (rows[monster.Name] is not string row)
            {
                continue;
            }
            string[] cells = row.Split(',');
            bool wrong = false;
            for (int n = 0; n < columns.Length && columns[n] < cells.Length; n++)
            {
                string own = monster.Value[n].GetString() ?? "";
                // another number below the mod's own is one of the game's groups, which somebody chose
                if (cells[columns[n]] != own && int.TryParse(cells[columns[n]], out int group) && group >= first)
                {
                    cells[columns[n]] = own;
                    wrong = true;
                }
            }
            if (wrong)
            {
                right[monster.Name] = string.Join(",", cells);
            }
        }
        foreach (var (monster, row) in right)
        {
            rows[monster] = row;
        }
        return right.Count;
    }
}
