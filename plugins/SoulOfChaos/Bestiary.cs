using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using HarmonyLib;
using Last.Management;
using Last.Map;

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
            AccessTools.Method(typeof(PictureBookSaveManager), nameof(PictureBookSaveManager.Registration)),
            prefix: new HarmonyMethod(typeof(Bestiary), nameof(RegistrationPrefix))
        );
        // the battle's own bookkeeping may reach the save data another way: on the field, any
        // count a copy has is moved onto its base monster
        harmony.Patch(
            AccessTools.Method(typeof(FieldMap), nameof(FieldMap.LateUpdate)),
            postfix: new HarmonyMethod(typeof(Bestiary), nameof(Tick))
        );
        Plugin.Log.LogInfo($"bestiary: {copies.Count} monster copies count as their base monsters");
    }

    private const int TickFrames = 30;

    private static void Tick()
    {
        if (Loading.Now || UnityEngine.Time.frameCount % TickFrames != 0)
        {
            return;
        }
        try
        {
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

    private static void RegistrationPrefix(ref int monsterId)
    {
        if (copies.TryGetValue(monsterId, out int baseId))
        {
            Plugin.Log.LogInfo($"bestiary: monster {monsterId} counted as {baseId}");
            monsterId = baseId;
        }
    }
}
