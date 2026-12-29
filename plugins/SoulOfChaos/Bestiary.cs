using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using HarmonyLib;
using Last.Battle;
using Last.Management;
using Last.Map;
using Last.Systems;
using SoulOfChaos.Core;
using BattleEnemies = Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppReferenceArray<Last.Battle.BattleEnemyData>;
using Counts = Il2CppSystem.Collections.Generic.Dictionary<int, int>;

namespace SoulOfChaos;

/// <summary>
/// The base monsters Soul of Chaos fields are copies with Dawn of Souls' AI, drops and resistances
/// (monster_copies.json, scripts/soc_monsters.py <c>REUSED_BASE</c>). A defeated copy is registered in
/// the bestiary as its base monster, as Dawn of Souls counts it.
/// </summary>
internal static class Bestiary
{
    private static readonly Dictionary<int, int> copies = new();

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, "monster_copies.json");
        if (!File.Exists(path))
        {
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            foreach (JsonProperty c in doc.RootElement.GetProperty("copies").EnumerateObject())
            {
                copies[int.Parse(c.Name)] = c.Value.GetInt32();
            }
        }
        harmony.Patch(
            AccessTools.Method(typeof(PictureBookUtility), nameof(PictureBookUtility.GetDefeatCounts)),
            postfix: new HarmonyMethod(typeof(Bestiary), nameof(DefeatsPostfix))
        );
        // a save may still have counts of a copy (from before copies were kept out of the bestiary's
        // table): on the field they are moved onto its base monster
        harmony.Patch(
            AccessTools.Method(typeof(FieldMap), nameof(FieldMap.LateUpdate)),
            postfix: new HarmonyMethod(typeof(Bestiary), nameof(Tick))
        );
        Plugin.Log.LogInfo($"bestiary: {copies.Count} monster copies count as their base monsters");
    }

    private const int TickFrames = 30;
    private const int FallenConditionType = 5; // condition.csv: KO

    private static void Tick()
    {
        if (Loading.Now || UnityEngine.Time.frameCount % TickFrames != 0)
        {
            return;
        }
        try
        {
            Ids.MoveCounts(); // first: the copies had old ids too
            var defeats = PictureBookSaveManager.Instance()?.SaveData?.MonsterDefeats;
            if (defeats == null)
            {
                return;
            }
            foreach (var (copy, baseId) in copies)
            {
                if (!defeats.ContainsKey(copy))
                {
                    continue;
                }
                int n = defeats[copy];
                defeats.Remove(copy);
                defeats[baseId] = (defeats.ContainsKey(baseId) ? defeats[baseId] : 0) + n;
                Plugin.Log.LogInfo($"bestiary: {n} defeats of monster {copy} counted as {baseId}");
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"bestiary: {e}");
        }
    }

    /// <summary>
    /// The end of a won battle counts the fallen by monster, but only those with a row in picture_book
    /// (<c>PictureBookUtility.GetDefeatCounts</c>, 0xcac260, called by <c>BattleController.StartWinResult</c>, FF1 PR
    /// 1.2.1.0, decompiled). A copy has none, as it would be an entry of its own: here its fallen are
    /// added to its base monster's, told fallen as the game tells it (a condition of type 5).
    /// </summary>
    private static void DefeatsPostfix(BattleEnemies source, Counts? __result)
    {
        if (source == null || __result == null)
        {
            return;
        }
        try
        {
            var fallen = new List<int>();
            foreach (BattleEnemyData enemy in source)
            {
                if (enemy?.MonsterMaster != null && Fallen(enemy))
                {
                    fallen.Add(enemy.MonsterMaster.Id);
                }
            }
            foreach (var (baseId, n) in OwnRows.CopiesByBase(fallen, copies))
            {
                __result[baseId] = (__result.ContainsKey(baseId) ? __result[baseId] : 0) + n;
                Plugin.Log.LogInfo($"bestiary: {n} beaten counted as monster {baseId}");
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"bestiary: copies not counted: {e}");
        }
    }

    private static bool Fallen(BattleEnemyData enemy)
    {
        var conditions = enemy.BattleUnitDataInfo?.Parameter?.CurrentConditionList;
        for (int i = 0; conditions != null && i < conditions.Count; i++)
        {
            if (conditions[i]?.ConditionType == FallenConditionType)
            {
                return true;
            }
        }
        return false;
    }
}
