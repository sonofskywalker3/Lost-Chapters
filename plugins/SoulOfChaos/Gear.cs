using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using HarmonyLib;
using Last.Data;
using Last.Data.User;
using Last.Defaine.Master;
using Last.Systems;
using SoulOfChaos.Core;

namespace SoulOfChaos;

/// <summary>
/// Dawn of Souls' equipment effects that FF1 PR's numbers can carry (items.json "gear", from
/// scripts/soc_items.py): the Red Cap's +25% max HP, the Sage's Mitre's +10% (as spell charges),
/// the Ultima Weapon's power from the wearer's HP. Postfixes on the parameter's confirmed values,
/// which the menus and battles both read.
/// </summary>
internal static class Gear
{
    private static int[] redCap = Array.Empty<int>(), mitre = Array.Empty<int>(), ultima = Array.Empty<int>();
    private static readonly Dictionary<int, int> weaponAttack = new();

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, "items.json");
        if (!File.Exists(path))
        {
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            if (!doc.RootElement.TryGetProperty("gear", out JsonElement g))
            {
                return;
            }
            redCap = Ids(g, "max_hp_25");
            mitre = Ids(g, "charges_10");
            ultima = Ids(g, "power_from_hp");
            foreach (int id in ultima)
            {
                if (g.TryGetProperty($"attack_{id}", out JsonElement a))
                {
                    weaponAttack[id] = a.GetInt32();
                }
            }
        }
        harmony.Patch(
            AccessTools.Method(typeof(PlayerCharacterParameter), nameof(PlayerCharacterParameter.ConfirmedMaxHp)),
            postfix: new HarmonyMethod(typeof(Gear), nameof(MaxHpPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(PlayerCharacterParameter), nameof(PlayerCharacterParameter.ConfirmedMaxMpCount)),
            postfix: new HarmonyMethod(typeof(Gear), nameof(ChargesPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(PlayerCharacterParameter), nameof(PlayerCharacterParameter.ConfirmedAttack)),
            postfix: new HarmonyMethod(typeof(Gear), nameof(AttackPostfix))
        );
        Plugin.Log.LogInfo($"gear: red cap {redCap.Length}, mitre {mitre.Length}, ultima {ultima.Length}");
    }

    internal static int[] Ids(JsonElement g, string name) =>
        g.TryGetProperty(name, out JsonElement e) ? e.EnumerateArray().Select(x => x.GetInt32()).ToArray() : Array.Empty<int>();

    internal static int Wearing(PlayerCharacterParameter p, int[] ids)
    {
        OwnedCharacterData? owner = p.parent;
        if (owner == null)
        {
            return -1;
        }
        foreach (int id in ids)
        {
            if (EquipUtility.IsEquipped(owner, id))
            {
                return id;
            }
        }
        return -1;
    }

    private static void MaxHpPostfix(PlayerCharacterParameter __instance, ref int __result)
    {
        try
        {
            if (redCap.Length > 0 && Wearing(__instance, redCap) >= 0)
            {
                __result = Rules.RedCapHp(__result);
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"gear: max hp: {e}");
        }
    }

    private static void ChargesPostfix(PlayerCharacterParameter __instance, AbilityLevelType levelType, ref int __result)
    {
        try
        {
            if (mitre.Length > 0 && Wearing(__instance, mitre) >= 0)
            {
                __result = Rules.MitreCharges(__result);
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"gear: charges: {e}");
        }
    }

    private static void AttackPostfix(PlayerCharacterParameter __instance, ref int __result)
    {
        try
        {
            if (ultima.Length == 0)
            {
                return;
            }
            int id = Wearing(__instance, ultima);
            // only in the attack: Dawn of Souls' status screen shows the row's attack
            if (id >= 0 && (Last.Battle.BattlePlugManager.Instance()?.IsBattle() ?? false))
            {
                __result = Rules.UltimaAttack(__result, weaponAttack.GetValueOrDefault(id), __instance.CurrentHP, __instance.ConfirmedMaxHp());
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"gear: attack: {e}");
        }
    }
}
