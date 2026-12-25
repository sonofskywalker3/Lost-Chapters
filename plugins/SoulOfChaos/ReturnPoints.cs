using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using HarmonyLib;
using Last.Entity.Field;
using Last.Management;
using Last.Map;
using SoulOfChaos.Core;

namespace SoulOfChaos;

/// <summary>
/// Exit's and Teleport's return points past Hellfire's small worlds, as Dawn of Souls keeps them: a door
/// onto a small world (or the canoe world 0xC6), or from one onto a Soul of Chaos floor, leaves FF1 PR's return-point stack as it is
/// (VehicleLogic.KeepsReturnPoints). FieldController.OnCacheTelepoPoint does nothing else (FF1 PR 1.2.1.0,
/// decompiled: TelepoCache.RemoveAll for a world area, else the provider's StackCache), so it is skipped. Runs
/// after Visits' door prefix, which rewrites the stairs' destination first.
/// </summary>
internal static class ReturnPoints
{
    private const string VisitsFile = "visits.json", WipeOutFile = "wipeout.json";
    private static readonly HashSet<int> smallWorlds = new(), socFloors = new();

    internal static void Install(Harmony harmony, string modFolder)
    {
        string visits = Path.Combine(modFolder, VisitsFile), wipe = Path.Combine(modFolder, WipeOutFile);
        if (!File.Exists(visits) || !File.Exists(wipe))
        {
            Plugin.Log.LogWarning("return points: no visits.json or wipeout.json; FF1 PR's doors keep their rule on the small worlds");
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(visits)))
        {
            // every map laid out as a world (the small worlds and Whisperwind's canoe world 0xC6)
            if (doc.RootElement.TryGetProperty("world_floors", out JsonElement worlds))
            {
                foreach (JsonElement m in worlds.EnumerateArray())
                {
                    smallWorlds.Add(m.GetInt32());
                }
            }
            else if (doc.RootElement.TryGetProperty("small_worlds", out JsonElement small))
            {
                foreach (JsonElement m in small.GetProperty("maps").EnumerateArray())
                {
                    smallWorlds.Add(m.GetProperty("map").GetInt32());
                }
            }
        }
        // wipeout.json names every Soul of Chaos floor (the entrances excepted), the small worlds included
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(wipe)))
        {
            foreach (JsonProperty p in doc.RootElement.EnumerateObject())
            {
                socFloors.Add(int.Parse(p.Name));
            }
        }
        harmony.Patch(
            AccessTools.Method(typeof(FieldController), nameof(FieldController.OnCacheTelepoPoint)),
            prefix: new HarmonyMethod(typeof(ReturnPoints), nameof(DoorPrefix)) { priority = Priority.Last }
        );
        Plugin.Log.LogInfo($"return points: doors on {smallWorlds.Count} world floors keep Exit's and Teleport's stack");
    }

    private static bool DoorPrefix(PropertyGotoMap propertyGotoMap)
    {
        int from = UserDataManager.Instance()?.CurrentMapId ?? -1;
        if (propertyGotoMap == null || !VehicleLogic.KeepsReturnPoints(from, propertyGotoMap.MapId, smallWorlds, socFloors))
        {
            return true;
        }
        Plugin.Log.LogInfo($"return points: door {from} -> {propertyGotoMap.MapId} keeps the stack");
        return false;
    }
}
