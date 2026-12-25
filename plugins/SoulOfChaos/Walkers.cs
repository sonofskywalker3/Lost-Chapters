using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using HarmonyLib;
using Last.Entity.Field;
using Last.Management;
using Last.Map;
using UnityEngine;

namespace SoulOfChaos;

/// <summary>
/// People wander as in Dawn of Souls (ROM 0x0805A834): one of the four directions at random, turned to even
/// when nothing can be done there; the step, or none when the cell is shut; then a rest, the same every time.
/// FF1 PR's own wander tries the other directions until one is free, rests 3.15 s give or take a fifth, and
/// starts each person up to 2.1 s after the map.
/// The builder lists them (walkers.json: map -> "npcs": object id -> the step's pace against the player's and
/// the rest in seconds, "closed": the door and stairs cells nobody wanders onto). FF1 PR has no pace beyond
/// the player's and none under an eighth of it but that one, so the pace of the slowest and the two fastest is
/// set through its own per-entity speed factor.
/// </summary>
internal static class Walkers
{
    private sealed record Floor(Dictionary<int, (float Pace, float Wait)> Npcs, HashSet<(int X, int Y)> Closed);

    private static readonly Dictionary<int, Floor> maps = new();
    private const string WalkersFile = "walkers.json";
    private static Floor? here;
    private static FieldController? field;

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, WalkersFile);
        if (!File.Exists(path))
        {
            Plugin.Log.LogWarning($"walkers: no {WalkersFile}; people wander at FF1 PR's own pace");
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            foreach (JsonProperty m in doc.RootElement.EnumerateObject())
            {
                var npcs = new Dictionary<int, (float, float)>();
                foreach (JsonProperty n in m.Value.GetProperty("npcs").EnumerateObject())
                {
                    npcs[int.Parse(n.Name)] = (n.Value[0].GetSingle(), n.Value[1].GetSingle());
                }
                var closed = new HashSet<(int, int)>();
                foreach (JsonElement c in m.Value.GetProperty("closed").EnumerateArray())
                {
                    closed.Add((c[0].GetInt32(), c[1].GetInt32()));
                }
                maps[int.Parse(m.Name)] = new Floor(npcs, closed);
            }
        }
        harmony.Patch(
            AccessTools.Method(typeof(FieldController), nameof(FieldController.EntitiesSetup)),
            postfix: new HarmonyMethod(typeof(Walkers), nameof(SetupPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(FieldNonPlayerAreaMoveController), nameof(FieldNonPlayerAreaMoveController.SearchDestPositionListInRange)),
            prefix: new HarmonyMethod(typeof(Walkers), nameof(SearchPrefix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(FieldNonPlayerControllerManager), nameof(FieldNonPlayerControllerManager.SetupNonPlayerControllerList)),
            postfix: new HarmonyMethod(typeof(Walkers), nameof(ControllersPostfix))
        );
        Plugin.Log.LogInfo($"walkers: on {maps.Count} maps");
    }

    /// <summary>On map setup each listed NPC's own move magnification (FieldEntity.EntityMoveMagnification,
    /// the game's per-entity speed factor) is set from its pace: 1 / pace.</summary>
    private static void SetupPostfix(FieldController __instance, Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppReferenceArray<FieldEntity> entities)
    {
        try
        {
            here = null;
            field = __instance;
            int map = UserDataManager.Instance()?.CurrentMapId ?? -1;
            if (entities == null || !maps.TryGetValue(map, out Floor? floor))
            {
                return;
            }
            here = floor;
            int n = 0;
            foreach (FieldEntity e in entities)
            {
                if (e?.Property != null && floor.Npcs.TryGetValue(e.Property.EntityId, out var walk))
                {
                    n++;
                    if (walk.Pace != 1f)
                    {
                        e.EntityMoveMagnification = 1f / walk.Pace;
                    }
                }
            }
            Plugin.Log.LogInfo($"walkers: map {map}: {n} people at Dawn of Souls' pace");
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"walkers: {ex}");
        }
    }

    /// <summary>FF1 PR lets its people set off up to 2.1 s apart; Dawn of Souls' all take their first step at once.</summary>
    private static void ControllersPostfix(FieldNonPlayerControllerManager __instance)
    {
        try
        {
            if (!maps.TryGetValue(UserDataManager.Instance()?.CurrentMapId ?? -1, out Floor? floor))
            {
                return;
            }
            foreach (FieldNonPlayerController c in __instance.nonPlayerControllerList)
            {
                if (c?.nonPlayerEntity?.Property != null && floor.Npcs.ContainsKey(c.nonPlayerEntity.Property.EntityId))
                {
                    c.startMoveLag = 0f;
                }
            }
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"walkers: start: {ex}");
        }
    }

    /// <summary>The rest is over and the game looks for a free direction among <paramref name="candidateDirList"/>:
    /// one is left in it, or none when its cell is a door or stairs. The game drops a shut one itself and
    /// then stops looking, its list being empty.</summary>
    private static void SearchPrefix(FieldNonPlayerAreaMoveController __instance, Il2CppSystem.Collections.Generic.List<Vector3> candidateDirList)
    {
        try
        {
            FieldNonPlayer? npc = __instance.nonPlayerEntity;
            if (here == null || field == null || candidateDirList == null || candidateDirList.Count == 0
                || npc?.Property == null || !here.Npcs.TryGetValue(npc.Property.EntityId, out var walk))
            {
                return;
            }
            __instance.moveIntervalSec = walk.Wait;
            Vector3 way = candidateDirList[UnityEngine.Random.Range(0, candidateDirList.Count)];
            candidateDirList.Clear();
            npc.LookAt(new Vector2(way.x, way.y), true);
            (int x, int y) = Beavers.Cell(field, npc);
            if (!here.Closed.Contains((x + (int)way.x, y - (int)way.y)))
            {
                candidateDirList.Add(way);
            }
        }
        catch (Exception ex)
        {
            here = null; // once, not every step
            Plugin.Log.LogError($"walkers: step: {ex}");
        }
    }
}
