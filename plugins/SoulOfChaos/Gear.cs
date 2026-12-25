using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text.Json;
using BepInEx.Unity.IL2CPP.Hook;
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
        HookCopies();
        Plugin.Log.LogInfo($"gear: red cap {redCap.Length}, mitre {mitre.Length}, ultima {ultima.Length}");
    }

    internal static int[] Ids(JsonElement g, string name) =>
        g.TryGetProperty(name, out JsonElement e) ? e.EnumerateArray().Select(x => x.GetInt32()).ToArray() : Array.Empty<int>();

    private const string CopyConstructor = "NativeMethodInfoPtr__ctor_Public_Void_PlayerCharacterParameter_OwnedCharacterData_";

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate void CopyFunction(IntPtr self, IntPtr source, IntPtr parent, IntPtr method);

    [ThreadStatic]
    private static OwnedCharacterData? copiedFrom;
    private static CopyFunction? copy, copyOriginal; // kept: the game calls them
    private static INativeDetour? copyHook;

    /// <summary>The menus, battles and refills work on copies of a member. A copy holds its HP and charges to its
    /// max before it has its equipment, so what the Red Cap and the Mitre add was cut off each time; while a copy
    /// is made, the member it is made from says what is worn. A native hook: Harmony cannot patch a constructor
    /// here.</summary>
    private static void HookCopies()
    {
        try
        {
            FieldInfo? info = typeof(PlayerCharacterParameter)
                .GetFields(BindingFlags.NonPublic | BindingFlags.Static)
                .FirstOrDefault(f => f.Name.StartsWith(CopyConstructor, StringComparison.Ordinal));
            if (info?.GetValue(null) is not IntPtr method || method == IntPtr.Zero)
            {
                Plugin.Log.LogWarning("gear: a member's copy constructor was not found; the Red Cap's and Mitre's gains are cut off in copies");
                return;
            }
            copy = Copy;
            copyHook = INativeDetour.CreateAndApply(Marshal.ReadIntPtr(method), copy, out copyOriginal);
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"gear: copies: {e}");
        }
    }

    private static void Copy(IntPtr self, IntPtr source, IntPtr parent, IntPtr method)
    {
        OwnedCharacterData? outer = copiedFrom; // a copy can be made while another is being made
        try
        {
            copiedFrom = source == IntPtr.Zero ? null : new PlayerCharacterParameter(source).parent;
        }
        catch (Exception e)
        {
            copiedFrom = null;
            Plugin.Log.LogError($"gear: copy: {e}");
        }
        try
        {
            // a failure of the game's own constructor goes on to the game: a half-made copy must not pass for a whole one
            copyOriginal!(self, source, parent, method);
        }
        finally
        {
            copiedFrom = outer;
        }
    }

    internal static int Wearing(PlayerCharacterParameter p, int[] ids)
    {
        OwnedCharacterData? owner = copiedFrom ?? p.parent;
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
