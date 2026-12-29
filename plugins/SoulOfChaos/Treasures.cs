using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using Last.Interpreter;
using SoulOfChaos.Core;

namespace SoulOfChaos;

/// <summary>
/// Which chests of the four dungeons the player has ever opened, and which dungeons the party has been in, kept in
/// the save's own flags (Core/PlaceLogic.cs has the rules). So both belong to the save slot, and go wherever the
/// save goes. Data: visits.json <c>chest_opened_flags</c>, and each dungeon's <c>visited_flag</c>.
/// </summary>
internal static class Treasures
{
    private const string DataFile = "visits.json", Key = "chest_opened_flags";
    private static readonly Dictionary<int, int> openedOnce = new(); // a chest's flag -> its second flag

    internal static void Load(string modFolder)
    {
        string path = Path.Combine(modFolder, DataFile);
        if (!File.Exists(path))
        {
            return;
        }
        using JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path));
        if (!doc.RootElement.TryGetProperty(Key, out JsonElement pairs))
        {
            Plugin.Log.LogWarning($"treasures: no {Key} in {DataFile}: only the current visit's chests are counted");
            return;
        }
        foreach (JsonElement pair in pairs.EnumerateArray())
        {
            openedOnce[pair[0].GetInt32()] = pair[1].GetInt32();
        }
    }

    /// <summary>Writes down what the save's visit has opened so far. To be called before a new visit takes its place,
    /// and as a save is loaded.</summary>
    internal static void Remember(DataStorage s)
    {
        List<int> add = PlaceLogic.ToRemember(Visits.All, Visits.CurrentIn(s), openedOnce, f => IsSet(s, f));
        foreach (int once in add)
        {
            ModStorage.Set(s, DataStorage.Category.kTreasureFlag1, once, 1);
        }
        if (add.Count > 0)
        {
            Plugin.Log.LogInfo($"treasures: {add.Count} more chests opened for the first time");
        }
    }

    /// <summary>A save is loaded, its flags in this version's places: one from 0.1.x learns which dungeons it has
    /// been in, by the flags the entrances set since, and which chests its last visit opened.</summary>
    internal static void Loaded(DataStorage s)
    {
        foreach (DungeonData d in PlaceLogic.BeenIn(Visits.All, Visits.CurrentIn(s), f => IsSet(s, f)))
        {
            if (d.VisitedFlag > 0 && s.Get(DataStorage.Category.kScenarioFlag1, d.VisitedFlag) == 0)
            {
                ModStorage.Set(s, DataStorage.Category.kScenarioFlag1, d.VisitedFlag, 1);
                Plugin.Log.LogInfo($"treasures: this save has been in {d.Name}");
            }
        }
        Remember(s);
    }

    internal static TreasureCount Count(DungeonData d)
    {
        DataStorage s = DataStorage.Instance;
        return PlaceLogic.Treasures(d, Visits.CurrentIn(s), openedOnce, f => IsSet(s, f));
    }

    private static bool IsSet(DataStorage s, int flag) => s.Get(DataStorage.Category.kTreasureFlag1, flag) != 0;
}
