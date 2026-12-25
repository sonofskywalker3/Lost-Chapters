using System;
using HarmonyLib;
using Last.Battle;
using Last.Data.Master;
using Last.Systems;

namespace SoulOfChaos;

/// <summary>
/// Abilities that need a mechanic FF1 PR lacks (only those abilities use it; every other rule in Soul of
/// Chaos battles is FF1 PR's own): Dawn of Souls' fixed-damage spells (type 23: their
/// power, no modifiers, no rolled miss; Excalipur does 1; never on a dead or stone target), from abilities.json's <c>fixed_damage</c>, applied in a
/// postfix on <c>CalcControllerProvider.GetMagicStatus</c>.
/// </summary>
internal static class DosBattle
{
    private static readonly System.Collections.Generic.Dictionary<int, int> fixedDamage = new();

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = System.IO.Path.Combine(modFolder, "abilities.json");
        if (!System.IO.File.Exists(path))
        {
            return;
        }
        using (var doc = System.Text.Json.JsonDocument.Parse(System.IO.File.ReadAllText(path)))
        {
            foreach (var f in doc.RootElement.GetProperty("fixed_damage").EnumerateObject())
            {
                fixedDamage[int.Parse(f.Name)] = f.Value.GetInt32();
            }
        }
        if (fixedDamage.Count == 0)
        {
            return;
        }
        harmony.Patch(
            AccessTools.Method(typeof(CalcControllerProvider), nameof(CalcControllerProvider.GetMagicStatus)),
            postfix: new HarmonyMethod(typeof(DosBattle), nameof(MagicPostfix)) { priority = Priority.First }
        );
        Plugin.Log.LogInfo($"dos battle: {fixedDamage.Count} fixed-damage abilities");
    }

    private static void MagicPostfix(CalcControllerProvider __instance, ICalcResult __result)
    {
        try
        {
            // FF1 PR's only miss on this path is for a target that cannot be struck (IsMissTarget): it stands.
            bool missed = __instance.target != null && BattleUtility.IsMissTarget(__instance.target);
            if (Core.Rules.FixedDamage(fixedDamage, __instance.ability?.Id, __result != null, missed) is int value)
            {
                __result!.GetConditions()?.Clear();
                __result.SetStatus(value, HitType.Hit, 1, new Il2CppSystem.Collections.Generic.List<Condition>(), false);
                Plugin.Log.LogInfo($"dos battle: ability {__instance.ability?.Id} does its fixed {value}");
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"dos battle: fixed damage: {e}");
        }
    }
}
