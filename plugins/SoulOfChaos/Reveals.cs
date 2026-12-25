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

namespace SoulOfChaos;

/// <summary>
/// An NPC Dawn of Souls redraws once a flag is set, on a floor that deals its NPCs' events each visit
/// (Feyhome 0xBC: a trickster faerie revealed, its start-up 0x7A and events 0x2353...). The NPC that
/// changes is the one holding that event this visit, which only the deal knows (Deals.cs), and FF1 PR
/// cannot change a sprite: the builder put a hidden copy in the new look on every dealt NPC's cell
/// (reveals.json: each placeholder's NPC and copy, each event's script and flag), and this hides the
/// holder and shows its copy once the flag is set, when the map is set up and when the flag changes.
/// </summary>
internal static class Reveals
{
    private sealed record Reveal(string Script, int Flag);

    private sealed record MapReveals(List<Reveal> Reveals, Dictionary<string, (int Npc, int Twin)> Slots);

    private static readonly Dictionary<int, MapReveals> maps = new();
    private static readonly Dictionary<int, FieldEntity> entities = new();  // object id -> entity, this map
    private static int currentMap = -1;
    private static int lastState = NoState;  // a bit per reveal whose flag is set
    private const int NoState = -1;
    private static readonly HashSet<int> hiddenByUs = new();  // originals this hid, shown again if unrevealed
    private const string RevealsFile = "reveals.json";

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, RevealsFile);
        if (!File.Exists(path))
        {
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            foreach (JsonProperty m in doc.RootElement.EnumerateObject())
            {
                var reveals = m.Value.GetProperty("reveals").EnumerateArray()
                    .Select(r => new Reveal(r.GetProperty("script").GetString() ?? "", r.GetProperty("flag").GetInt32()))
                    .ToList();
                var slots = new Dictionary<string, (int, int)>();
                foreach (JsonProperty s in m.Value.GetProperty("slots").EnumerateObject())
                {
                    var ids = s.Value.EnumerateArray().Select(x => x.GetInt32()).ToArray();
                    slots[s.Name] = (ids[0], ids[1]);
                }
                maps[int.Parse(m.Name)] = new MapReveals(reveals, slots);
            }
        }
        if (maps.Count == 0)
        {
            return;
        }
        harmony.Patch(
            AccessTools.Method(typeof(FieldController), nameof(FieldController.EntitiesSetup)),
            postfix: new HarmonyMethod(typeof(Reveals), nameof(SetupPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(FieldMap), nameof(FieldMap.LateUpdate)),
            postfix: new HarmonyMethod(typeof(Reveals), nameof(Tick))
        );
        Plugin.Log.LogInfo($"reveals: {maps.Count} dealt floors redraw an NPC once its trick has played");
    }

    private static bool FlagSet(int flag) => DataStorage.Instance.Get(DataStorage.Category.kScenarioFlag1, flag) != 0;

    private static void SetupPostfix(Il2CppReferenceArray<FieldEntity> entities)
    {
        try
        {
            Reveals.entities.Clear();
            lastState = NoState;
            currentMap = UserDataManager.Instance()?.CurrentMapId ?? -1;
            if (!maps.ContainsKey(currentMap) || entities == null)
            {
                return;
            }
            foreach (FieldEntity e in entities)
            {
                if (e?.Property != null)
                {
                    Reveals.entities[e.Property.EntityId] = e;
                }
            }
            // every twin hidden now; the flags are read from the next tick on, once the floor's own
            // start-up (which resets a new floor's flags) has run
            foreach (var (_, twin) in maps[currentMap].Slots.Values)
            {
                Set(twin, false);
            }
            hiddenByUs.Clear();
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"reveals: {ex}");
        }
    }

    /// <summary>Every frame: the flag is set under the event's black fade, and the look has to have
    /// changed before the fade in starts to show it.</summary>
    private static void Tick()
    {
        if (Loading.Now || entities.Count == 0 || DataStorage.Instance == null)
        {
            return;
        }
        try
        {
            if ((UserDataManager.Instance()?.CurrentMapId ?? -1) == currentMap)
            {
                Apply(force: false);
            }
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"reveals: {ex}");
        }
    }

    /// <summary>Each dealt NPC's copy hidden, then for every revealed event its holder hidden and its
    /// copy shown. Runs again only when a flag has changed (or on setup).</summary>
    private static void Apply(bool force)
    {
        MapReveals m = maps[currentMap];
        int state = 0;
        for (int i = 0; i < m.Reveals.Count; i++)
        {
            state |= FlagSet(m.Reveals[i].Flag) ? 1 << i : 0;
        }
        if (!force && state == lastState)
        {
            return;
        }
        lastState = state;
        DealMap? deal = Deals.MapOf(currentMap);
        uint seed = Visits.Current()?.Seed ?? 0;
        var shown = new HashSet<string>();
        if (deal != null)
        {
            foreach (Reveal r in m.Reveals.Where(r => FlagSet(r.Flag)))
            {
                string? holder = DealLogic.HolderOf(deal, r.Script, seed, currentMap);
                if (holder != null)
                {
                    shown.Add(holder);
                }
            }
        }
        foreach (var (placeholder, (npc, twin)) in m.Slots)
        {
            bool revealed = shown.Contains(placeholder);
            if (revealed && !hiddenByUs.Contains(npc))
            {
                // the twin takes the original's place where it stands now (a faerie may have wandered)
                if (entities.TryGetValue(npc, out FieldEntity? o) && entities.TryGetValue(twin, out FieldEntity? t) && o != null && t != null)
                {
                    StandIn(t, o);
                }
                Set(npc, false);
                hiddenByUs.Add(npc);
            }
            else if (!revealed && hiddenByUs.Remove(npc))
            {
                Set(npc, true);  // only an original this hid is shown again (the map's checks hide others)
            }
            Set(twin, revealed);
        }
        Plugin.Log.LogInfo($"reveals: map {currentMap}: {shown.Count} revealed ({state:x})");
    }

    /// <summary>The copy stands where the NPC stood, facing the same way. It has been wandering unseen, and a
    /// step it is still taking would put it back on its own path: that step is dropped first.</summary>
    private static void StandIn(FieldEntity copy, FieldEntity npc)
    {
        copy.ClearAutoMove(true);
        copy.OverwriteEntityPosition(npc);
        if (npc.IsMoving && UnityEngine.Object.FindObjectOfType<FieldMap>()?.fieldController is FieldController fc)
        {
            copy.transform.position = Beavers.World(fc, Beavers.Cell(fc, npc), copy); // never left between two cells
        }
        copy.LookAt(npc.directionVector, true);
    }

    private static void Set(int objectId, bool visible)
    {
        if (entities.TryGetValue(objectId, out FieldEntity? e) && e != null)
        {
            if (visible)
            {
                e.Show();
            }
            else
            {
                e.Hide();
            }
        }
    }
}
