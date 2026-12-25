using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using HarmonyLib;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using Last.Entity.Field;
using Last.Management;
using Last.Map;

namespace SoulOfChaos;

/// <summary>
/// Everyone is back when a floor is entered again. Dawn of Souls places a floor's people afresh on every
/// visit and its start-up then removes those whose flag is set. FF1 PR keeps the last few maps in memory, people
/// and all: one a script has hidden stays hidden on the next visit, whatever its flag says (Toy Town's boy was
/// gone, so its stairs could not be won). So on map setup, before the floor's own start-up script runs, every
/// NPC and boss's orb of a Soul of Chaos floor that is switched off is switched on again: a boss beaten on one
/// visit stands there on the next. A battle does not set the map up again, and no event puts a
/// boss's group on the map a second time, so nobody comes back in the middle of a visit.
/// Installed before the parts that hide NPCs on setup.
/// </summary>
internal static class People
{
    private const string FloorsFile = "wipeout.json"; // names every Soul of Chaos floor, its towns and houses
    private static readonly HashSet<int> floors = new();

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, FloorsFile);
        if (!File.Exists(path))
        {
            Plugin.Log.LogWarning($"people: no {FloorsFile}; someone hidden on one visit may be missing on the next");
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            foreach (JsonProperty p in doc.RootElement.EnumerateObject())
            {
                floors.Add(int.Parse(p.Name));
            }
        }
        harmony.Patch(
            AccessTools.Method(typeof(FieldController), nameof(FieldController.EntitiesSetup)),
            postfix: new HarmonyMethod(typeof(People), nameof(SetupPostfix)) { priority = Priority.First }
        );
        Plugin.Log.LogInfo($"people: back on every visit, {floors.Count} floors");
    }

    private static void SetupPostfix(Il2CppReferenceArray<FieldEntity> entities)
    {
        try
        {
            int map = UserDataManager.Instance()?.CurrentMapId ?? -1;
            if (entities == null || !floors.Contains(map))
            {
                return;
            }
            int back = 0;
            foreach (FieldEntity e in entities)
            {
                bool person = e?.TryCast<FieldNonPlayer>() != null || e?.TryCast<FieldMapObjectAnimDefault>() != null;
                // a boss's orb is in an event group: FF1 PR switches the group's objects on again before this,
                // but leaves one that was hidden see-through
                if (person && e!.Property != null && (!e.gameObject.activeSelf || e.fadeAlpha == 0f))
                {
                    e.Show();
                    back++;
                }
            }
            if (back > 0)
            {
                Plugin.Log.LogInfo($"people: map {map}: {back} hidden on an earlier visit are back");
            }
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"people: {ex}");
        }
    }
}
