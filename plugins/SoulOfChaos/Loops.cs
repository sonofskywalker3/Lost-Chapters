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
/// Dawn of Souls' objects that never stand still (the giant's Star Ruby sparkles, the wandering spirits
/// flicker) go through their pictures all the time, at one rate, whether they move or not. FF1 PR stops
/// a field sprite on its last picture whenever it is put down, turned or done with a step
/// (<c>SpriteAnimLastFieldEntity.Stop</c>), and plays it slower the slower its owner walks. The builder lists
/// the objects (loops.json: map -> object ids); each one stopped is set going again where it was in its round,
/// before it is drawn. Off the map the round starts over: an event's sprite shows its first picture first.
/// </summary>
internal static class Loops
{
    private const string LoopsFile = "loops.json";
    private const string Standing = "Default"; // the one animation the builder gives such an object

    private const float Fresh = -1f; // not on the map yet

    private sealed class Loop
    {
        internal readonly FieldSpriteEntity Entity;
        internal float At = Fresh; // seconds into its round

        internal Loop(FieldSpriteEntity entity) => Entity = entity;
    }

    private static readonly Dictionary<int, HashSet<int>> maps = new();
    private static readonly List<Loop> loops = new();
    private static int currentMap = -1;

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, LoopsFile);
        if (!File.Exists(path))
        {
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            foreach (JsonProperty m in doc.RootElement.EnumerateObject())
            {
                maps[int.Parse(m.Name)] = m.Value.EnumerateArray().Select(o => o.GetInt32()).ToHashSet();
            }
        }
        harmony.Patch(
            AccessTools.Method(typeof(FieldController), nameof(FieldController.EntitiesSetup)),
            postfix: new HarmonyMethod(typeof(Loops), nameof(SetupPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(FieldMap), nameof(FieldMap.LateUpdate)),
            postfix: new HarmonyMethod(typeof(Loops), nameof(Tick))
        );
        Plugin.Log.LogInfo($"loops: {maps.Count} maps have objects that never stand still");
    }

    private static void SetupPostfix(Il2CppReferenceArray<FieldEntity> entities)
    {
        try
        {
            int map = UserDataManager.Instance()?.CurrentMapId ?? -1;
            if (map != currentMap)
            {
                loops.Clear();
                currentMap = map;
            }
            if (entities == null || !maps.TryGetValue(map, out HashSet<int>? listed))
            {
                return;
            }
            foreach (FieldEntity e in entities)
            {
                if (e?.Property == null || !listed.Contains(e.Property.EntityId))
                {
                    continue;
                }
                if (e.TryCast<FieldSpriteEntity>() is FieldSpriteEntity s)
                {
                    loops.RemoveAll(l => l.Entity == null || l.Entity == s);
                    loops.Add(new Loop(s));
                }
            }
            Plugin.Log.LogInfo($"loops: map {map}: {loops.Count} objects never stand still");
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"loops: {ex}");
        }
    }

    private static void Tick(FieldMap __instance)
    {
        if (Loading.Now || loops.Count == 0 || (UserDataManager.Instance()?.CurrentMapId ?? -1) != currentMap)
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
            foreach (Loop l in loops)
            {
                if (l.Entity != null && l.Entity.gameObject.activeInHierarchy)
                {
                    Keep(controller, l);
                }
            }
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"loops: {ex}");
            loops.Clear(); // once, not every frame
        }
    }

    private static void Keep(FieldController controller, Loop l)
    {
        SpriteAnimLastFieldEntity? anim = l.Entity.spriteAnimLastField;
        if (anim == null)
        {
            return;
        }
        Vector3 cell = controller.ConvertWorldPositionToCellPosition(l.Entity.transform.position);
        if (cell.x < 0 || cell.y < 0)
        {
            l.At = Fresh;
            return;
        }
        if (l.At == Fresh || !anim.IsPlay || anim.PlayingMode != AnimationPlayMode.Loop)
        {
            anim.LoopPlay(Standing);
            anim.nowAnimTime = Mathf.Max(l.At, 0f);
            anim.UpdateAnim(); // draws the picture of that moment instead of the first
        }
        anim.SetTimeScale(1f);
        l.At = anim.nowAnimTime;
    }
}
