using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using HarmonyLib;
using Last.Management;
using Last.Map;
using Last.Map.Renderer;
using Last.UI;

namespace SoulOfChaos;

/// <summary>
/// The minimap on the floors laid out as worlds (Hellfire's small worlds, Whisperwind's 0xC6): the floor's own,
/// as on every other floor. FF1 PR shows a world-type map its world overlay instead, the picture that the
/// save's GPS id names (gps.csv), which is the base game's world with its towns. Two places ask which to use
/// (FF1 PR 1.2.1.0, decompiled): MapUIManager.SetActiveNavi(isWorld) shows the overlay or the floor minimap, and
/// FieldMap.UpdatePlayerStatePlay opens the large map by MapUIManager.CheckCurrentWorldMap. Both are told the
/// floor is no world; the save's GPS data is not touched. A third, FieldController.MapSetup, switches the minimap's
/// own tile layers on and has them updated on every floor except a world-type map, where it switches them off (the
/// frame then holds nothing but the party's arrow): they are switched on here. A fourth,
/// MapUIManager.UpdateController, asks the is-this-a-world callback each frame and then moves either the overlay's
/// marker or the minimap's arrow: the arrow is moved here after it. Data: visits.json "world_floors".
/// </summary>
internal static class Minimap
{
    private const string VisitsFile = "visits.json";
    private static readonly HashSet<int> worldFloors = new();
    private static bool arrowFailed;

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, VisitsFile);
        if (!File.Exists(path))
        {
            Plugin.Log.LogWarning("minimap: no visits.json; the world floors show FF1 PR's world map");
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            if (doc.RootElement.TryGetProperty("world_floors", out JsonElement floors))
            {
                foreach (JsonElement m in floors.EnumerateArray())
                {
                    worldFloors.Add(m.GetInt32());
                }
            }
        }
        // each its own code in GameAssembly.dll (rva c26f90, c241f0)
        harmony.Patch(
            AccessTools.Method(typeof(MapUIManager), nameof(MapUIManager.SetActiveNavi)),
            prefix: new HarmonyMethod(typeof(Minimap), nameof(NaviPrefix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(MapUIManager), nameof(MapUIManager.CheckCurrentWorldMap)),
            postfix: new HarmonyMethod(typeof(Minimap), nameof(WorldMapPostfix))
        );
        // called by MapSetup after it has dealt with the layers
        harmony.Patch(
            AccessTools.Method(typeof(FieldController), nameof(FieldController.EntitiesSetup)),
            postfix: new HarmonyMethod(typeof(Minimap), nameof(LayersPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(MapUIManager), nameof(MapUIManager.UpdateController)),
            postfix: new HarmonyMethod(typeof(Minimap), nameof(ArrowPostfix))
        );
        Plugin.Log.LogInfo($"minimap: {worldFloors.Count} world floors show their own");
    }

    private static bool OnWorldFloor() => worldFloors.Contains(UserDataManager.Instance()?.CurrentMapId ?? -1);

    private static void LayersPostfix(FieldController __instance)
    {
        try
        {
            MinimapViewMapRenderer? layers = OnWorldFloor() ? __instance.miniMapViewMapRenderer : null;
            if (layers == null || layers.gameObject.activeSelf)
            {
                return;
            }
            EntityManager.Instance.RegisterEntity(layers);
            layers.gameObject.SetActive(true);
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"minimap: the floor's layers stay off: {e}");
        }
    }

    /// <summary>The two steps UpdateController takes for the minimap on a floor that is no world.</summary>
    private static void ArrowPostfix(MapUIManager __instance)
    {
        if (arrowFailed || !OnWorldFloor())
        {
            return;
        }
        try
        {
            GpsPlayerMonitor? party = __instance.playerMonitor;
            UiMiniMap? minimap = __instance.minimap;
            if (party == null || minimap == null)
            {
                return;
            }
            minimap.SetPlayerPoint(party.GetMinimapPosition(), party.GetDirection(), true);
            minimap.ObservePointItem(party);
        }
        catch (Exception e)
        {
            // runs every frame: one line, then FF1 PR's own arrow
            arrowFailed = true;
            Plugin.Log.LogError($"minimap: the arrow stays where it was: {e}");
        }
    }

    private static void NaviPrefix(ref bool isWorld)
    {
        if (isWorld && OnWorldFloor())
        {
            isWorld = false;
        }
    }

    private static void WorldMapPostfix(ref bool __result)
    {
        if (__result && OnWorldFloor())
        {
            __result = false;
        }
    }
}
