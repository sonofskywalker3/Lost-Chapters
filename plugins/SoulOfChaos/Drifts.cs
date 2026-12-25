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
using SoulOfChaos.Core;
using UnityEngine;

namespace SoulOfChaos;

/// <summary>
/// An added Dawn of Souls sprite its event moves by single pixels (the giant's Star Ruby on 0xB7,
/// event 0x2362), which FF1 PR's scripts cannot do: the builder lists each such object with its path
/// (drifts.json: map -> object id -> [frame, x, y]); the event's script puts it on the leader's cell
/// and takes it away, and this moves that one object along its path in between (DriftTrack).
/// Only the objects listed are touched.
/// Party puppets (the inns' stand-ins, puppet_drifts.json: the cue flag, then map -> cues, each cue puppet id
/// -> path): the script sets the cue flag as it starts the stand-ins' walk; the map's next cue starts on the
/// puppets named (PuppetOffsets), whose pictures and shadows are moved from where the game has
/// them (PictureShift), so their walk keeps to its cells; the flag is cleared when the paths are over and the
/// puppets stand, which the
/// script waits for.
/// </summary>
internal static class Drifts
{
    private const string DriftsFile = "drifts.json";
    private const string PuppetFile = "puppet_drifts.json";
    private static readonly Dictionary<int, List<Dictionary<int, List<DriftStep>>>> cues = new();
    private static readonly PuppetOffsets puppets = new();
    private static readonly Dictionary<int, PictureShift> shifts = new();
    private static int cueFlag = -1;
    private static int nextCue;
    private static bool cueTaken;
    private static readonly Dictionary<int, Dictionary<int, List<DriftStep>>> maps = new();
    private static readonly List<(FieldEntity Entity, DriftTrack Track)> tracked = new();
    private static int currentMap = -1;

    internal static void Install(Harmony harmony, string modFolder)
    {
        ReadPuppets(Path.Combine(modFolder, PuppetFile));
        string path = Path.Combine(modFolder, DriftsFile);
        if (!File.Exists(path) && cues.Count == 0)
        {
            return;
        }
        if (File.Exists(path))
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            foreach (JsonProperty m in doc.RootElement.EnumerateObject())
            {
                var objects = new Dictionary<int, List<DriftStep>>();
                foreach (JsonProperty o in m.Value.EnumerateObject())
                {
                    objects[int.Parse(o.Name)] = o.Value.EnumerateArray()
                        .Select(s => new DriftStep(s[0].GetInt32(), s[1].GetInt32(), s[2].GetInt32()))
                        .ToList();
                }
                maps[int.Parse(m.Name)] = objects;
            }
        }
        harmony.Patch(
            AccessTools.Method(typeof(FieldController), nameof(FieldController.EntitiesSetup)),
            postfix: new HarmonyMethod(typeof(Drifts), nameof(SetupPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(FieldMap), nameof(FieldMap.LateUpdate)),
            postfix: new HarmonyMethod(typeof(Drifts), nameof(Tick))
        );
        Plugin.Log.LogInfo($"drifts: {maps.Count} maps move an added sprite by pixels, {cues.Count} party puppets");
    }

    private static List<DriftStep> Steps(JsonElement a) =>
        a.EnumerateArray().Select(s => new DriftStep(s[0].GetInt32(), s[1].GetInt32(), s[2].GetInt32())).ToList();

    private static void ReadPuppets(string path)
    {
        if (!File.Exists(path))
        {
            return;
        }
        using JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path));
        cueFlag = doc.RootElement.GetProperty("flag").GetInt32();
        foreach (JsonProperty m in doc.RootElement.GetProperty("maps").EnumerateObject())
        {
            cues[int.Parse(m.Name)] = m.Value.EnumerateArray()
                .Select(c => c.EnumerateObject().ToDictionary(o => int.Parse(o.Name), o => Steps(o.Value)))
                .ToList();
        }
    }

    private static void SetupPostfix(Il2CppReferenceArray<FieldEntity> entities)
    {
        try
        {
            tracked.Clear();
            puppets.Clear();
            shifts.Clear();
            nextCue = 0;
            cueTaken = false;
            currentMap = UserDataManager.Instance()?.CurrentMapId ?? -1;
            if (cueFlag >= 0 && DataStorage.Instance != null)
            {
                ModStorage.Set(DataStorage.Instance, DataStorage.Category.kScenarioFlag1, cueFlag, 0);  // no cue left over
            }
            if (entities == null || !maps.TryGetValue(currentMap, out var objects))
            {
                return;
            }
            foreach (FieldEntity e in entities)
            {
                if (e?.Property != null && objects.TryGetValue(e.Property.EntityId, out List<DriftStep>? steps))
                {
                    tracked.Add((e, new DriftTrack(steps)));
                }
            }
            Plugin.Log.LogInfo($"drifts: map {currentMap}: {tracked.Count} objects");
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"drifts: {ex}");
        }
    }

    private static void Tick(FieldMap __instance)
    {
        if (Loading.Now)
        {
            return;
        }
        bool cued = cues.ContainsKey(currentMap);
        if ((tracked.Count == 0 && !cued) || (UserDataManager.Instance()?.CurrentMapId ?? -1) != currentMap)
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
            if (cued)
            {
                TickPuppets(controller);
            }
            foreach (var (e, track) in tracked)
            {
                if (e == null)
                {
                    continue;
                }
                Vector3 cell = controller.ConvertWorldPositionToCellPosition(e.transform.position);
                Vector3 local = e.transform.localPosition;
                (float X, float Y)? to = track.Step(cell.x >= 0 && cell.y >= 0, (local.x, local.y), Time.time);
                if (to is (float x, float y))
                {
                    e.transform.localPosition = new Vector3(x, y, local.z);
                }
            }
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"drifts: {ex}");
        }
    }

    private static void Shift(Transform? picture, int x, int y)
    {
        if (picture == null)
        {
            return;
        }
        int key = picture.GetInstanceID();  // a replaced picture starts afresh
        if (!shifts.TryGetValue(key, out PictureShift? shift))
        {
            shifts[key] = shift = new PictureShift();
        }
        Vector3 now = picture.localPosition;
        (float toX, float toY) = shift.Move((now.x, now.y), x, y);
        picture.localPosition = new Vector3(toX, toY, now.z);
    }

    private static void TickPuppets(FieldController controller)
    {
        DataStorage? storage = DataStorage.Instance;
        if (storage == null)
        {
            return;
        }
        List<Dictionary<int, List<DriftStep>>> list = cues[currentMap];
        bool cue = storage.Get(DataStorage.Category.kScenarioFlag1, cueFlag) != 0;
        if (cue && !cueTaken)
        {
            cueTaken = true;
            if (nextCue < list.Count)  // more cues than built: the flag is cleared below, never a hang
            {
                puppets.Start(list[nextCue], Time.time);
                Plugin.Log.LogInfo($"drifts: map {currentMap}: cue {nextCue} on {list[nextCue].Count} party puppets");
                nextCue++;
            }
        }
        puppets.Step(Time.time);
        bool walking = false;
        foreach (var (id, (x, y)) in puppets.Offsets)
        {
            FieldCharaEntity? e = controller.GetFieldEntity(id)?.TryCast<FieldCharaEntity>();
            if (e == null)
            {
                continue;
            }
            // every frame, not only when it changes: a new picture for a puppet starts with none
            Shift(e.offsetObject?.transform, x, y);
            Shift(e.shadowEntity?.ShadowVisualInstance?.transform, x, y);
            walking |= e.IsMoving;
        }
        if (cue && !puppets.Running && !walking)
        {
            cueTaken = false;
            ModStorage.Set(storage, DataStorage.Category.kScenarioFlag1, cueFlag, 0);  // the script's wait ends
        }
    }
}
