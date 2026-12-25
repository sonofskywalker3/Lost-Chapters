using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using HarmonyLib;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using Last.Entity.Field;
using Last.Management;
using Last.Map;
using UnityEngine;

namespace SoulOfChaos;

/// <summary>
/// An added Dawn of Souls sprite that stands off its cell and in front of the party (the "!" over a
/// talker: half a cell to the right, before the leader, who is drawn over everyone else on a cell).
/// FF1 PR's scripts place objects by whole cells; the game's own <c>FieldCharaEntity.ChangeOffset</c>
/// moves an object's picture and leaves its cell alone. The builder lists the objects
/// (offsets.json: map -> object id -> [x, y, front], x and y in pixels, y up); each gets its offset
/// once, the first time an event puts it on the map. Only the objects listed are touched.
/// </summary>
internal static class Offsets
{
    private const string OffsetsFile = "offsets.json";
    private static readonly Dictionary<int, Dictionary<int, (int X, int Y, float Front)>> maps = new();
    private static readonly List<(FieldCharaEntity Entity, (int X, int Y, float Front) By)> waiting = new();
    private static int currentMap = -1;

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, OffsetsFile);
        if (!File.Exists(path))
        {
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            foreach (JsonProperty m in doc.RootElement.EnumerateObject())
            {
                maps[int.Parse(m.Name)] = m.Value.EnumerateObject().ToDictionary(
                    o => int.Parse(o.Name),
                    o => (o.Value[0].GetInt32(), o.Value[1].GetInt32(), o.Value[2].GetSingle()));
            }
        }
        harmony.Patch(
            AccessTools.Method(typeof(FieldController), nameof(FieldController.EntitiesSetup)),
            postfix: new HarmonyMethod(typeof(Offsets), nameof(SetupPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(FieldMap), nameof(FieldMap.LateUpdate)),
            postfix: new HarmonyMethod(typeof(Offsets), nameof(Tick))
        );
        Plugin.Log.LogInfo($"offsets: {maps.Count} maps draw an added sprite off its cell");
    }

    private static void SetupPostfix(Il2CppReferenceArray<FieldEntity> entities)
    {
        try
        {
            waiting.Clear();
            currentMap = UserDataManager.Instance()?.CurrentMapId ?? -1;
            if (entities == null || !maps.TryGetValue(currentMap, out var objects))
            {
                return;
            }
            foreach (FieldEntity e in entities)
            {
                if (e?.Property != null && objects.TryGetValue(e.Property.EntityId, out var by)
                    && e.TryCast<FieldCharaEntity>() is FieldCharaEntity chara)
                {
                    waiting.Add((chara, by));
                }
            }
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"offsets: {ex}");
        }
    }

    private static void Tick(FieldMap __instance)
    {
        if (Loading.Now || waiting.Count == 0 || (UserDataManager.Instance()?.CurrentMapId ?? -1) != currentMap)
        {
            return;
        }
        try
        {
            FieldController? controller = __instance?.fieldController;
            if (controller == null)
            {
                return;
            }
            for (int i = waiting.Count - 1; i >= 0; i--)
            {
                (FieldCharaEntity e, var by) = waiting[i];
                if (e == null)
                {
                    waiting.RemoveAt(i);
                    continue;
                }
                Vector3 cell = controller.ConvertWorldPositionToCellPosition(e.transform.position);
                if (cell.x < 0 || cell.y < 0)
                {
                    continue;  // still off the map
                }
                waiting.RemoveAt(i);  // before the call: one that fails is not tried every frame
                e.ChangeOffset(by.X, by.Y, 0, 0, -by.Front);
                Plugin.Log.LogInfo($"offsets: map {currentMap}: object {e.Property.EntityId} by {by.X}, {by.Y}, "
                    + $"front {by.Front}; depth {e.VisualParent?.localPosition.z}, the leader's {controller.player?.VisualParent?.localPosition.z}");
            }
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"offsets: {ex}");
        }
    }
}
