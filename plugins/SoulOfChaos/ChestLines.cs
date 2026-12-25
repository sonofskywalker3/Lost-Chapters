using System;
using System.Collections.Generic;
using HarmonyLib;
using Last.Entity.Field;
using Last.Map;

namespace SoulOfChaos;

/// <summary>
/// A Soul of Chaos chest's "full" and "empty" lines are Dawn of Souls' own (dialogue 0xF1
/// and 0xF2, from the player's ROM in each language). FF1 PR's treasure action reads its two lines from the message_conclusion master
/// (MAX_POSSESSION_TREASURE_BOX_CONTENT, NO_TREASURE_BOX_CONTENT) into its own fields
/// countOverMessageKey and emptyMessageKey (interop Last.Map.EventActionTreasure, FF1 PR 1.2.1.0);
/// before it shows either, they are set to the mod's keys on a Soul of Chaos map and back to FF1 PR's
/// own anywhere else, so base-game chests keep FF1 PR's lines.
/// </summary>
internal static class ChestLines
{
    private const string FullKey = "MSG_SOC_CHEST_FULL";  // soc_floor.MSG_CHEST_FULL
    private const string EmptyKey = "MSG_SOC_CHEST_EMPTY";  // soc_floor.MSG_CHEST_EMPTY

    // FF1 PR's own keys, read from the action before the first change
    private static readonly Dictionary<IntPtr, (string Full, string Empty)> own = new();

    internal static void Install(Harmony harmony)
    {
        var prefix = new HarmonyMethod(typeof(ChestLines), nameof(Prefix));
        harmony.Patch(AccessTools.Method(typeof(EventActionTreasure), nameof(EventActionTreasure.EmptyMessage)), prefix: prefix);
        harmony.Patch(AccessTools.Method(typeof(EventActionTreasure), nameof(EventActionTreasure.GetMessage)), prefix: prefix);
        Plugin.Log.LogInfo("chest lines: Dawn of Souls' full and empty lines on Soul of Chaos maps");
    }

    private static void Prefix(EventActionTreasure __instance)
    {
        try
        {
            IntPtr key = __instance.Pointer;
            if (!own.ContainsKey(key))
            {
                own[key] = (__instance.countOverMessageKey, __instance.emptyMessageKey);
            }
            bool soc = Battles.OnSocMap();
            __instance.countOverMessageKey = soc ? FullKey : own[key].Full;
            __instance.emptyMessageKey = soc ? EmptyKey : own[key].Empty;
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"chest lines: {e}");
        }
    }
}
