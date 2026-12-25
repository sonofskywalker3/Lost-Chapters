using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using HarmonyLib;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using Last.Entity.Field;
using Last.Interpreter;
using Last.Management;
using Last.Map;
using Last.Map.Renderer;
using Object = UnityEngine.Object;

namespace SoulOfChaos;

/// <summary>
/// A task floor's stairs stay hidden until its task is done, as on Dawn of Souls (Feyhome 0xBC and the
/// desert town 0xC1: opcode 0x75; 0xB0: 0x9A; 0xC8: 0x87; Toy Town 0xD1: 0xA8). The builder put a tile
/// region over the stairs cell (visits.json <c>task_stairs</c>: its object id, the flags that are all set
/// once the task is done, and the floor tiles beside the stairs); while a flag is clear the region's
/// frames show those floor tiles, the way <c>Chests.cs</c> shows floor for a chest a visit does not roll.
/// When the last flag is set on the floor the stairs are drawn again in the next frame: the event sets it
/// under its white flash, 8 frames from the fade back (soc_stairs.set_at_reveal).
/// </summary>
internal static class Stairs
{
    private sealed record Task(int Map, int Region, int[] Flags, int[] Floor);

    private sealed class Hidden
    {
        internal FieldTileAnimRegionEntity Region = null!;
        internal Task Task = null!;
        internal readonly List<(MapTileUVData Cell, Il2CppReferenceArray<TileMapTileAnimData> Frames)> Frames = new();
    }

    private static readonly List<Task> tasks = new();
    private static Hidden? hidden;  // the stairs hidden on the map the party is on

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, "visits.json");
        if (!File.Exists(path))
        {
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            if (!doc.RootElement.TryGetProperty("task_stairs", out JsonElement list))
            {
                return;
            }
            foreach (JsonElement t in list.EnumerateArray())
            {
                tasks.Add(new Task(
                    t.GetProperty("map").GetInt32(),
                    t.GetProperty("region").GetInt32(),
                    t.GetProperty("flags").EnumerateArray().Select(f => f.GetInt32()).ToArray(),
                    t.GetProperty("floor").EnumerateArray().Select(f => f.GetInt32()).ToArray()
                ));
            }
        }
        if (tasks.Count == 0)
        {
            return;
        }
        harmony.Patch(
            AccessTools.Method(typeof(FieldController), nameof(FieldController.EntitiesSetup)),
            postfix: new HarmonyMethod(typeof(Stairs), nameof(SetupPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(FieldMap), nameof(FieldMap.LateUpdate)),
            postfix: new HarmonyMethod(typeof(Stairs), nameof(Tick))
        );
        Plugin.Log.LogInfo($"stairs: {tasks.Count} task floors hide their stairs until the task is done");
    }

    private static bool Done(Task t) =>
        t.Flags.All(f => DataStorage.Instance.Get(DataStorage.Category.kScenarioFlag1, f) != 0);

    private static void SetupPostfix(Il2CppReferenceArray<FieldEntity> entities)
    {
        try
        {
            try
            {
                Show();  // an earlier map's change, put back (FF1 PR keeps a map's frame data)
            }
            catch (Exception ex)
            {
                Plugin.Log.LogInfo($"stairs: an earlier map's stairs were not put back ({ex.GetType().Name})");
            }
            int map = UserDataManager.Instance()?.CurrentMapId ?? -1;
            Task? task = tasks.FirstOrDefault(t => t.Map == map);
            if (task == null || entities == null || Done(task))
            {
                return;
            }
            foreach (FieldEntity e in entities)
            {
                FieldTileAnimRegionEntity? region = e?.TryCast<FieldTileAnimRegionEntity>();
                if (region?.Property != null && region.Property.ObjectId == task.Region)
                {
                    Hide(region, task);
                    return;
                }
            }
            Plugin.Log.LogWarning($"stairs: map {map}: no region {task.Region}");
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"stairs: {ex}");
        }
    }

    private static void Hide(FieldTileAnimRegionEntity region, Task task)
    {
        var datas = region.animationUVDatas;
        if (datas == null || datas.Length != task.Floor.Length)
        {
            Plugin.Log.LogWarning($"stairs: map {task.Map}: the region holds {datas?.Length ?? 0} cells, {task.Floor.Length} expected");
            return;
        }
        var record = new Hidden { Region = region, Task = task };
        for (int i = 0; i < datas.Length; i++)
        {
            var frames = datas[i].tileAnimDatas;
            record.Frames.Add((datas[i], frames));
            var own = new Il2CppReferenceArray<TileMapTileAnimData>(frames.Length);
            for (int f = 0; f < own.Length; f++)
            {
                own[f] = new TileMapTileAnimData { duration = frames[f].duration, tileid = task.Floor[i] };
            }
            datas[i].tileAnimDatas = own;
        }
        region.ForceUpdateAnimationLastFrame();
        Reflect();
        hidden = record;
        Plugin.Log.LogInfo($"stairs: map {task.Map}: hidden until the task is done");
    }

    /// <summary>The hidden stairs drawn again.</summary>
    private static void Show()
    {
        if (hidden == null)
        {
            return;
        }
        Hidden h = hidden;
        hidden = null;
        if (h.Region == null)
        {
            return;
        }
        foreach (var (cell, frames) in h.Frames)
        {
            cell.tileAnimDatas = frames;
            cell.Reset();
        }
        h.Region.ForceUpdateAnimationLastFrame();
        Reflect();
    }

    private static void Reflect()
    {
        foreach (BaseMapRenderer r in Object.FindObjectsOfType<BaseMapRenderer>())
        {
            r.ReflectUvDatas();
        }
    }

    private static void Tick()
    {
        if (Loading.Now || hidden == null || DataStorage.Instance == null)
        {
            return;
        }
        try
        {
            if ((UserDataManager.Instance()?.CurrentMapId ?? -1) == hidden.Task.Map && Done(hidden.Task))
            {
                int map = hidden.Task.Map;
                Show();
                Plugin.Log.LogInfo($"stairs: map {map}: the task is done, the stairs appear");
            }
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"stairs: {ex}");
        }
    }
}
