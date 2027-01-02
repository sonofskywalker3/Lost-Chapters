using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using HarmonyLib;
using Last.Camera;
using Last.Management;
using Last.Map;
using Last.Map.Renderer;
using Last.UI;
using UnityEngine;
using Camera = UnityEngine.Camera;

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
/// The water of a small world is no tile but the picture behind the map (FarBGLayer), and the minimap's camera takes
/// only the minimap's own tiles (MinimapViewMapRenderer puts them on layer 18): the sea and the rivers were left
/// empty, on the large map too, which is drawn with the same camera's mask (FieldMap.ShowExpandMinimap). On those
/// floors the camera takes the water's layer as well. Data: visits.json "small_worlds".
/// The large map is a picture taken as it opens, by FieldController.ScreenShot (rva 7b1900). From the airship that
/// takes the bird's-eye camera's view and leaves the layers asked for aside, so the sheet stays empty. There the
/// picture is taken the way it is on foot.
/// </summary>
internal static class Minimap
{
    private const string VisitsFile = "visits.json";
    private static readonly HashSet<int> worldFloors = new();
    private static readonly HashSet<int> watered = new();
    private static int? ownMask;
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
            if (doc.RootElement.TryGetProperty("small_worlds", out JsonElement small))
            {
                foreach (JsonElement m in small.GetProperty("maps").EnumerateArray())
                {
                    watered.Add(m.GetProperty("map").GetInt32());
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
            AccessTools.Method(typeof(FieldController), nameof(FieldController.EntitiesSetup)),
            postfix: new HarmonyMethod(typeof(Minimap), nameof(WaterPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(MapUIManager), nameof(MapUIManager.UpdateController)),
            postfix: new HarmonyMethod(typeof(Minimap), nameof(ArrowPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(FieldController), nameof(FieldController.ScreenShot)),
            prefix: new HarmonyMethod(typeof(Minimap), nameof(AirshipPicturePrefix))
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

    /// <summary>The minimap's camera takes the water behind a small world, and on every other map what FF1 PR's
    /// own takes.</summary>
    private static void WaterPostfix(FieldController __instance)
    {
        try
        {
            Camera? camera = CommonCamera.Instance?.CameraFieldMinimapRT;
            if (camera == null)
            {
                return;
            }
            ownMask ??= camera.cullingMask;
            int mask = ownMask.Value;
            GameObject? water = __instance.mainViewMapRenderer?.farBGLayer;
            if (water != null && watered.Contains(UserDataManager.Instance()?.CurrentMapId ?? -1))
            {
                foreach (UnityEngine.Renderer part in water.GetComponentsInChildren<UnityEngine.Renderer>(true))
                {
                    mask |= 1 << part.gameObject.layer;
                }
                Plugin.Log.LogInfo($"minimap: the water behind the map is drawn (camera mask {ownMask.Value:x} -> {mask:x})");
            }
            camera.cullingMask = mask;
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"minimap: the water stays off: {e}");
        }
    }

    /// <summary>The large map's picture from the airship: the floor as it is drawn on foot, which FF1 PR keeps but
    /// hides in flight (FieldController.ChangeViewBird, rva 79ca10). Shown and hidden again with FF1 PR's own two
    /// calls, for hiding also takes the tiles' opacity. The bird's-eye copy of the same tiles has its own centre and
    /// is kept out of the picture. The field's camera has another size in flight, and the
    /// picture on foot reads it and gives it to the tiles' camera too: it lends the tiles' size for the moment.
    /// Only the map screen asks for layers of its own; a menu's backdrop stays the bird's-eye view.</summary>
    private static bool AirshipPicturePrefix(
        FieldController __instance,
        float scale,
        int cullingMask,
        int loopType,
        bool whole,
        MapScreenShotProcedure.ScreenShotOverrideChangeSize overrideCallback,
        ref RenderTexture __result
    )
    {
        if (cullingMask <= 0 || __instance.MapViewType != ViewType.Bird || !OnWorldFloor())
        {
            return true;
        }
        MainViewMapRenderer? floor = __instance.mainViewMapRenderer;
        GameObject? bird = __instance.birdViewMapRenderer?.gameObject;
        Camera? field = CommonCamera.Instance?.CameraFieldMain;
        Camera? tiles = CommonCamera.Instance?.CameraFieldTileMap;
        if (floor == null || bird == null || field == null || tiles == null || floor.gameObject.activeSelf)
        {
            return true;
        }
        float fieldSize = field.orthographicSize;
        float tilesSize = tiles.orthographicSize;
        int layers = tiles.cullingMask;
        bool birdShown = bird.activeSelf;
        try
        {
            bird.SetActive(false);
            field.orthographicSize = tilesSize;
            floor.Show(0f);
            __result = __instance.ScreenShotMainView(scale, cullingMask, loopType, whole, overrideCallback);
            return false;
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"minimap: the large map stays empty from the airship: {e}");
            return true;
        }
        finally
        {
            floor.Hide(0f);
            bird.SetActive(birdShown);
            field.orthographicSize = fieldSize;
            tiles.orthographicSize = tilesSize;
            tiles.cullingMask = layers;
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
