using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using HarmonyLib;
using Last.Interpreter;
using SoulOfChaos.Core;

namespace SoulOfChaos;

/// <summary>
/// Moves a save made before the mod's flags moved (2026-11-30) into the new layout, once, as it
/// loads: a postfix on <c>LoadData.RestoreSaveData</c>, which FF1 PR 1.2.1.0 runs when a loaded
/// save's map is about to be set up, its flags already read (at <c>DataStorage.Deserialize</c> the
/// save's map is not known yet: 0 in both the user data and the storage, seen 2026-11-30). The rules are in Core/FlagMigration.cs; the plan is visits.json
/// <c>migration</c>. A visit roll marks the save as in the new layout too (<see cref="MarkNewLayout"/>).
/// </summary>
internal static class Migration
{
    private const string DataFile = "visits.json";
    private static MigrationPlan? plan;

    private sealed class Bits : IFlagBits
    {
        private readonly DataStorage s;
        internal Bits(DataStorage s) => this.s = s;
        public int Scenario(int bit) => s.Get(DataStorage.Category.kScenarioFlag1, bit);
        public void SetScenario(int bit, int value) => ModStorage.Set(s, DataStorage.Category.kScenarioFlag1, bit, value);
        public int Treasure(int bit) => s.Get(DataStorage.Category.kTreasureFlag1, bit);
        public void SetTreasure(int bit, int value) => ModStorage.Set(s, DataStorage.Category.kTreasureFlag1, bit, value);
        public void RepairTreasure(int bit, int value) =>
            ModStorage.RepairBase(s, DataStorage.Category.kTreasureFlag1, bit, value, "a save from before the flags moved");
    }

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, DataFile);
        if (!File.Exists(path))
        {
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            if (!doc.RootElement.TryGetProperty("migration", out JsonElement m))
            {
                Plugin.Log.LogWarning("migration: no plan in visits.json");
                return;
            }
            plan = Parse(m);
        }
        harmony.Patch(
            AccessTools.Method(typeof(Last.Map.LoadData), nameof(Last.Map.LoadData.RestoreSaveData)),
            postfix: new HarmonyMethod(typeof(Migration), nameof(RestorePostfix))
        );
        Plugin.Log.LogInfo("migration: saves from before the flags moved are moved as they load");
    }

    private static List<(int, int)> Pairs(JsonElement e) =>
        e.EnumerateArray().Select(p => (p[0].GetInt32(), p[1].GetInt32())).ToList();

    private static MigrationPlan Parse(JsonElement m) => new(
        m.GetProperty("layout_flag").GetInt32(),
        Pairs(m.GetProperty("scenario_moves")),
        m.GetProperty("shared")[0].GetInt32(),
        m.GetProperty("shared")[1].GetInt32(),
        Pairs(m.GetProperty("chest_moves")),
        Pairs(m.GetProperty("treasure_repairs")),
        m.GetProperty("old_whisperwind_chests").EnumerateArray().Select(x => x.GetInt32()).ToList()
    );

    /// <summary>A new visit: the save's flags are the new layout's from now on.</summary>
    internal static void MarkNewLayout(DataStorage s)
    {
        if (plan != null)
        {
            ModStorage.Set(s, DataStorage.Category.kScenarioFlag1, plan.LayoutFlag, 1);
        }
        Ids.MarkNew(s);
    }

    private static void RestorePostfix(Last.Map.LoadData __instance)
    {
        try
        {
            DataStorage? s = DataStorage.Instance;
            if (plan == null || __instance == null || s == null)
            {
                return;
            }
            int map = __instance.MapId;
            VisitState? visit = Visits.CurrentIn(s);
            DungeonData? d = visit == null ? null : Visits.Dungeon(visit.Dungeon);
            // a visit in progress, and the save on one of its dungeon's maps other than the entrance
            bool onFloor = d != null && map != d.Entrance && Visits.DungeonOf(map) == d.Index;
            Ids.Loaded(s);
            string? found = FlagMigration.Run(new Bits(s), plan, onFloor) switch
            {
                MigrationResult.Moved => "a save from before the flags moved, now moved",
                MigrationResult.NothingToMove => "a save with none of the mod's old flags, nothing to move",
                _ => null,
            };
            if (found != null)
            {
                Plugin.Log.LogInfo($"migration: {found} (map {map}, on a visit's floor: {onFloor})");
            }
            Treasures.Loaded(s);
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"migration: {e}");
        }
    }
}
