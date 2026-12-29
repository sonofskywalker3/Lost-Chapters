using System;
using System.IO;
using HarmonyLib;
using Last.Data.Master;
using Last.Interpreter;
using Last.Management;
using SoulOfChaos.Core;

namespace SoulOfChaos;

/// <summary>
/// Moves the mod's things in a save made with 0.1.0 or 0.1.1 to the ids they have now (Core/IdMigration.cs has the
/// rules, ids.json the ids). Every way FF1 PR 1.2.1.0 reads a save file ends in <c>SaveSlotData.CreateSlotListData</c>,
/// and what is loaded later is what that object holds then; Save Rescue takes out of a save what the game does not
/// know in the same place, so this comes before it. It is done in memory: the file changes when the player saves.
/// The bestiary's counts are one list for all saves and move by themselves (<see cref="MoveCounts"/>).
/// </summary>
internal static class Ids
{
    private const string DataFile = "ids.json";
    private const string SaveRescueGuid = "sonofskywalker3.ffpr.saverescue";
    private const int AnyContent = 62; // "Empty", which every game has
    private const int HighestCount = 9999; // the bestiary's own limit
    private static IdPlan? plan;

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, DataFile);
        if (!File.Exists(path))
        {
            Plugin.Log.LogWarning($"ids: no {DataFile}: a save made with 0.1.1 or older keeps its old ids");
            return;
        }
        plan = IdPlan.Parse(File.ReadAllText(path));
        harmony.Patch(
            AccessTools.Method(typeof(SaveSlotData), nameof(SaveSlotData.CreateSlotListData)),
            prefix: new HarmonyMethod(typeof(Ids), nameof(ReadPrefix)) { before = new[] { SaveRescueGuid }, priority = Priority.First }
        );
        // the bestiary opened from the title, before any save is loaded
        harmony.Patch(
            AccessTools.Method(typeof(PictureBookClient), nameof(PictureBookClient.GetPictureBooks)),
            prefix: new HarmonyMethod(typeof(Ids), nameof(MoveCounts))
        );
        Plugin.Log.LogInfo($"ids: {plan.Contents.Count} things and {plan.Monsters.Count} monsters of 0.1.x saves are moved as they load");
    }

    private static void ReadPrefix(SaveSlotData __instance)
    {
        try
        {
            if (plan == null || string.IsNullOrEmpty(__instance.UserData) || string.IsNullOrEmpty(__instance.DataStorage))
            {
                return;
            }
            if (ContentName(AnyContent) == null)
            {
                Plugin.Log.LogWarning($"ids: save {__instance.Id}: read before the game's tables, not looked at");
                return;
            }
            MovedSave r = IdMigration.Run(__instance.UserData, __instance.DataStorage, plan, ContentName);
            if (r.Result == IdResult.RowsMissing)
            {
                Plugin.Log.LogError($"ids: save {__instance.Id}: not moved: this game has no row of the mod's for [{string.Join(" ", r.Contents)}]");
            }
            if (r.Result != IdResult.Moved)
            {
                return;
            }
            __instance.UserData = r.User;
            __instance.DataStorage = r.Storage;
            Plugin.Log.LogInfo($"ids: save {__instance.Id}: a 0.1.x save, moved [{string.Join(" ", r.Contents)}] (in memory only)");
        }
        catch (Exception e)
        {
            // the save stays as it was read
            Plugin.Log.LogError($"ids: save {__instance.Id}: not changed: {e}");
        }
    }

    private static string? ContentName(int id) => MasterManager.Instance?.GetData<Content>(id)?.MesIdName;

    private static string? MonsterName(int id) => MasterManager.Instance?.GetData<Monster>(id)?.MesIdName;

    /// <summary>A save has been loaded, its flags are there: the bestiary first, whose rule reads the marks.</summary>
    internal static void Loaded(DataStorage s)
    {
        Count(plan != null && s.Get(DataStorage.Category.kScenarioVariable, plan.VisitVariable) != 0);
        MarkNew(s);
    }

    /// <summary>Marks a save whose party has not been in a dungeon yet: whatever of the mod it finds has the new ids.
    /// One that has been there is marked as it is read, or stays unmarked because it could not be moved.</summary>
    internal static void MarkNew(DataStorage s)
    {
        if (plan != null && s.Get(DataStorage.Category.kScenarioVariable, plan.VisitVariable) == 0)
        {
            ModStorage.Set(s, DataStorage.Category.kScenarioFlag1, plan.MovedFlag, 1);
        }
    }

    /// <summary>Moves the bestiary's counts of the mod's monsters from their 0.1.x ids. The bestiary keeps every flag any
    /// save ever had: with the old flag and without the new one, it was last written by 0.1.x. Both are set together
    /// from this version on, and only after this has run.</summary>
    internal static void MoveCounts() => Count(visited: false);

    /// <param name="visited">Whether the save just loaded has been in a dungeon: as good as the old flag, which a save
    /// from before 0.1.0 does not have yet.</param>
    private static void Count(bool visited)
    {
        try
        {
            var book = PictureBookSaveManager.Instance()?.SaveData;
            var counts = book?.MonsterDefeats;
            var flags = book?.ScenarioFlags;
            if (plan == null || counts == null || flags == null || flags.Count <= plan.LayoutFlag
                || (flags[plan.LayoutFlag] == 0 && !visited) || flags[plan.MovedFlag] != 0)
            {
                return;
            }
            foreach (MovedRow m in IdMigration.CountsToMove(plan, id => counts.ContainsKey(id), MonsterName))
            {
                int n = counts[m.Old];
                counts.Remove(m.Old);
                counts[m.New] = Math.Min(HighestCount, (counts.ContainsKey(m.New) ? counts[m.New] : 0) + n);
                Plugin.Log.LogInfo($"ids: bestiary: {n} defeats of monster {m.Old} are {m.New}'s");
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"ids: bestiary: {e}");
        }
    }
}
