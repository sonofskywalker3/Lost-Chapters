using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using HarmonyLib;
using Last.Management;
using SoulOfChaos.Core;

namespace SoulOfChaos;

/// <summary>
/// The save list names a save made on a Soul of Chaos floor by its place in that save's own visit
/// (B2..., in the language played), not by the build's fixed order: the slot's title key is the map's
/// (Visits.cs rewrites it for the visit being played), so each slot gets a key of its own whose text is worked
/// out from the slot's saved scenario variables (the visit's dungeon, floor and seed). A side map's save (a
/// shop, an inn) is named by the floor it belongs to, as Dawn of Souls' list does (ROM 0x08065400). A
/// postfix on <c>SaveSlotData.CreateSlotListData</c>, where the slot's area and location keys are set. FF1 PR may
/// read the slots on another thread, so the game's texts are left alone there: the name's key is only noted, and
/// <c>Visits.TitlePrefix</c> writes the name when the list asks for it.
/// </summary>
internal static class SaveList
{
    private const int VarDungeon = Visits.VarDungeon, VarFloor = Visits.VarFloor, VarSeed = Visits.VarSeed;

    private static readonly ConcurrentDictionary<string, string> names = new(); // a slot's own key: its floor's name key

    /// <summary>The floor name's key a slot's own key stands for; null for any other key.</summary>
    internal static string? NameOf(string key) => names.TryGetValue(key, out string? name) ? name : null;

    internal static void Install(Harmony harmony)
    {
        harmony.Patch(
            AccessTools.Method(typeof(SaveSlotData), nameof(SaveSlotData.CreateSlotListData)),
            postfix: new HarmonyMethod(typeof(SaveList), nameof(SlotPostfix))
        );
    }

    private static void SlotPostfix(SaveSlotData __instance)
    {
        try
        {
            string location = __instance.CurrentLocation ?? "";
            string prefix = Visits.FloorTitlePrefix;
            if (prefix.Length == 0 || !location.StartsWith(prefix, StringComparison.Ordinal)
                || !int.TryParse(location.Substring(prefix.Length), out int map))
            {
                return;
            }
            using JsonDocument doc = JsonDocument.Parse(__instance.DataStorage ?? "{}");
            if (!doc.RootElement.TryGetProperty("global", out JsonElement g) || g.GetArrayLength() <= VarSeed)
            {
                return;
            }
            int dungeon = g[VarDungeon].GetInt32();
            DungeonData? d = dungeon > 0 ? Visits.Dungeon(dungeon - 1) : null;
            if (d == null)
            {
                return;
            }
            var visit = new VisitState(d.Index, g[VarFloor].GetInt32(), unchecked((uint)g[VarSeed].GetInt32()));
            string? name = Visits.NameKey(d, visit, map);
            if (name == null)
            {
                return;
            }
            string key = $"{location}_slot{__instance.Id}";
            names[key] = name;
            __instance._CurrentLocation_k__BackingField = key;
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"save list: {e}");
        }
    }
}
