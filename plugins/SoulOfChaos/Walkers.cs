using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using HarmonyLib;
using Last.Entity.Field;
using Last.Management;
using Last.Map;
using SoulOfChaos.Core;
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
/// A small world lists the ground that is shut to people too ("shut": mountains, water). Nobody wanders onto it, and
/// the party, who pushes aside whoever it walks into, pushes nobody there. Which walls stop them: PeopleWalls.cs.
/// </summary>
internal static class Walkers
{
    private sealed record Floor(Dictionary<int, (float Pace, float Wait)> Npcs, HashSet<(int X, int Y)> Closed,
        HashSet<(int X, int Y)> Shut);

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
                maps[int.Parse(m.Name)] = new Floor(npcs, Cells(m.Value, "closed"), Cells(m.Value, "shut"));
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
        harmony.Patch(
            AccessTools.Method(typeof(FieldNonPlayerController), nameof(FieldNonPlayerController.HitPlayer)),
            prefix: new HarmonyMethod(typeof(Walkers), nameof(PushPrefix)),
            finalizer: new HarmonyMethod(typeof(Walkers), nameof(PushFinalizer))
        );
        harmony.Patch(
            AccessTools.Method(typeof(FieldNonPlayerController), nameof(FieldNonPlayerController.CrossOverEntity)),
            prefix: new HarmonyMethod(typeof(Walkers), nameof(SwapPrefix))
        );
        PeopleWalls.Install(harmony);
        Plugin.Log.LogInfo($"walkers: on {maps.Count} maps");
    }

    private static HashSet<(int X, int Y)> Cells(JsonElement map, string list)
    {
        var cells = new HashSet<(int, int)>();
        if (map.TryGetProperty(list, out JsonElement listed))
        {
            foreach (JsonElement c in listed.EnumerateArray())
            {
                cells.Add((c[0].GetInt32(), c[1].GetInt32()));
            }
        }
        return cells;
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

    /// <summary>Whether this is one of the people of a small world, and the field's vehicles.</summary>
    internal static bool OnSmallWorld(FieldNonPlayerController person, out TransportationController? vehicles)
    {
        vehicles = field?.transportation;
        return vehicles != null && OnSmallWorld(person.nonPlayerEntity);
    }

    private static bool OnSmallWorld(FieldNonPlayer? npc) =>
        here != null && here.Shut.Count > 0 && npc?.Property != null && here.Npcs.ContainsKey(npc.Property.EntityId);

    /// <summary>Whether the party is exactly above one of the people of a small world.</summary>
    internal static bool IsAbove(FieldPlayer party, FieldNonPlayer npc) =>
        field != null && OnSmallWorld(npc) && Beavers.Cell(field, party) == Beavers.Cell(field, npc);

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
            (int, int) to = (x + (int)way.x, y - (int)way.y);
            // whoever stands on shut ground already may leave it
            if (!here.Closed.Contains(to) && (!here.Shut.Contains(to) || here.Shut.Contains((x, y))))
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

    /// <summary>The party walks into somebody: the game pushes them to a free cell beside them, trying its own four
    /// directions (also outside the place they wander in). For this one call the shut ones are taken out.</summary>
    private static void PushPrefix(FieldNonPlayerController __instance, FieldPlayer player, out Vector3[]? __state)
    {
        __state = null;
        try
        {
            FieldNonPlayer? npc = __instance.nonPlayerEntity;
            var directions = __instance.candidateDirections;
            if (here == null || field == null || here.Shut.Count == 0 || npc?.Property == null || player == null
                || directions == null || !here.Npcs.ContainsKey(npc.Property.EntityId))
            {
                return;
            }
            Vector3[] own = directions; // copied out of the game's array, to be put back
            (int X, int Y)[]? ways = PushLogic.Ways(
                Array.ConvertAll(own, d => ((int)d.x, -(int)d.y)),
                Beavers.Cell(field, npc), Beavers.Cell(field, player), here.Shut.Contains);
            if (ways == null)
            {
                return;
            }
            __state = own;
            for (int i = 0; i < ways.Length; i++)
            {
                directions[i] = new Vector3(ways[i].X, -ways[i].Y, own[i].z);
            }
        }
        catch (Exception ex)
        {
            here = null;
            Plugin.Log.LogError($"walkers: push: {ex}");
        }
    }

    /// <summary>A finalizer, so that the directions go back also when the game's own code throws.</summary>
    private static void PushFinalizer(FieldNonPlayerController __instance, Vector3[]? __state)
    {
        if (__state == null)
        {
            return;
        }
        try
        {
            for (int i = 0; i < __state.Length; i++)
            {
                __instance.candidateDirections[i] = __state[i];
            }
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"walkers: push: back: {ex}");
        }
    }

    /// <summary>With no free cell beside them the two change places: not where the party is on ground that is shut to
    /// the other, as in the canoe on a river.</summary>
    private static bool SwapPrefix(FieldNonPlayerController __instance, FieldEntity targetEntity)
    {
        try
        {
            FieldNonPlayer? npc = __instance.nonPlayerEntity;
            return here == null || field == null || here.Shut.Count == 0 || targetEntity == null || npc?.Property == null
                || !here.Npcs.ContainsKey(npc.Property.EntityId) || !here.Shut.Contains(Beavers.Cell(field, targetEntity));
        }
        catch (Exception ex)
        {
            here = null;
            Plugin.Log.LogError($"walkers: swap: {ex}");
            return true;
        }
    }
}
