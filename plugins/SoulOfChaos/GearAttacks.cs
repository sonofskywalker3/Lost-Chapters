using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using HarmonyLib;
using Last.Battle;
using Last.Battle.Function;
using Last.Data;
using Last.Data.Master;
using Last.Systems;
using SoulOfChaos.Core;

namespace SoulOfChaos;

/// <summary>
/// Dawn of Souls' equipment effects that live in the attack itself (items.json "gear", from
/// scripts/soc_items.py): the Rune Axe's critical on every hit that lands, the Orichalcum's drain
/// (and its heal of an undead target), the Elven Cloak's cancelled hit, the Sage's Staff's stronger
/// Holy, the Red Jacket's immunity to fire.
///
/// Where: FF1 PR's physical routine, CalcExecuteFF1.PhysicalExecution, has no wrapper in the
/// BepInEx interop (it returns a ValueTuple), but it has one caller,
/// CalcControllerProvider.GetFightStatus (found by scanning the game's code for calls to it),
/// which is in the interop, holds the attacker, the target and the ability, and returns a result
/// that can be rewritten (ICalcResult.SetStatus). Spells go through GetMagicStatus the same way.
/// </summary>
internal static class GearAttacks
{
    private static int[] runeAxe = Array.Empty<int>(), orichalcum = Array.Empty<int>(), cloak = Array.Empty<int>(), staff = Array.Empty<int>(), jacket = Array.Empty<int>();
    private static int holyAbility = -1, undeadSpecies = -1, fireAttribute = -1;
    private static readonly Random random = new();
    private const int LogLimit = 30;
    private static int logged;

    // The Rune Axe's critical comes from the game's own calculation: for that one attack the
    // wielder's critical rate is answered past any roll. FF1 PR rolls one number a swing for both
    // the hit and the critical, and lowers the critical rate to the hit rate, so every swing that
    // lands is a critical and the others still miss: Dawn of Souls' rule (its hit test reads no
    // Rune Axe flag, ROM 0x0807B34A). Raising the temporary critical rate is not enough: FF1 PR
    // caps the rate at MAX_CRITICAL_RATE 100, half the roll's range (seen 2026-11-29).
    private const int SureRate = 1000;
    private static IntPtr sureCritical = IntPtr.Zero;

    private sealed class Boost
    {
        internal PlayerCharacterParameter Wielder = null!;
        internal int Accuracy;
        internal IntPtr Before; // the answer in force before this attack (calls may nest)
        internal bool Undone;
    }

    /// <summary>The attack's boost taken back, once, whatever happened in between.</summary>
    private static void Undo(Boost? boost)
    {
        if (boost == null || boost.Undone)
        {
            return;
        }
        boost.Undone = true;
        sureCritical = boost.Before;
        try
        {
            boost.Wielder.TemporaryAccuracyRate = boost.Accuracy;
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"gear: rune axe: accuracy not restored: {e}");
        }
    }

    /// <summary>Runs even when the game's calculation throws.</summary>
    private static Exception? FightFinalizer(Boost? __state, Exception? __exception)
    {
        Undo(__state);
        return __exception;
    }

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
            runeAxe = Gear.Ids(g, "sure_critical");
            orichalcum = Gear.Ids(g, "drain_quarter");
            cloak = Gear.Ids(g, "cancel_third");
            staff = Gear.Ids(g, "holy_half_more");
            jacket = Gear.Ids(g, "fire_immune");
            holyAbility = g.TryGetProperty("holy_ability", out JsonElement h) ? h.GetInt32() : -1;
            undeadSpecies = g.TryGetProperty("undead_species", out JsonElement u) ? u.GetInt32() : -1;
            fireAttribute = g.TryGetProperty("fire_attribute", out JsonElement fa) ? fa.GetInt32() : -1;
        }
        if (runeAxe.Length + orichalcum.Length + cloak.Length + jacket.Length > 0)
        {
            harmony.Patch(
                AccessTools.Method(typeof(CalcControllerProvider), nameof(CalcControllerProvider.GetFightStatus)),
                prefix: new HarmonyMethod(typeof(GearAttacks), nameof(FightPrefix)),
                postfix: new HarmonyMethod(typeof(GearAttacks), nameof(FightPostfix)),
                finalizer: new HarmonyMethod(typeof(GearAttacks), nameof(FightFinalizer))
            );
        }
        if (orichalcum.Length > 0)
        {
            harmony.Patch(
                AccessTools.Method(typeof(BattleBasicFunction), nameof(BattleBasicFunction.CreateDamageView)),
                prefix: new HarmonyMethod(typeof(GearAttacks), nameof(NumberPrefix))
            );
        }
        if (runeAxe.Length > 0)
        {
            harmony.Patch(
                AccessTools.Method(typeof(PlayerCharacterParameter), nameof(PlayerCharacterParameter.ConfirmedCriticalRate)),
                postfix: new HarmonyMethod(typeof(GearAttacks), nameof(CriticalPostfix))
            );
        }
        if ((staff.Length > 0 && holyAbility > 0) || jacket.Length > 0)
        {
            harmony.Patch(
                AccessTools.Method(typeof(CalcControllerProvider), nameof(CalcControllerProvider.GetMagicStatus)),
                postfix: new HarmonyMethod(typeof(GearAttacks), nameof(MagicPostfix))
            );
        }
        harmony.Patch(
            AccessTools.Method(typeof(RegenerationConditionFunction), nameof(RegenerationConditionFunction.Update)),
            prefix: new HarmonyMethod(typeof(GearAttacks), nameof(RegenPrefix))
        );
        Plugin.Log.LogInfo($"gear: rune axe {runeAxe.Length}, orichalcum {orichalcum.Length}, elven cloak {cloak.Length}, sage's staff {staff.Length}, red jacket {jacket.Length}");
    }

    private static void Note(string what)
    {
        if (logged++ < LogLimit)
        {
            Plugin.Log.LogInfo($"gear: {what}");
        }
    }

    private static PlayerCharacterParameter? Wearer(CharacterParameterBase? unit, int[] ids)
    {
        PlayerCharacterParameter? p = ids.Length == 0 ? null : unit?.TryCast<PlayerCharacterParameter>();
        return p != null && Gear.Wearing(p, ids) >= 0 ? p : null;
    }

    /// <summary>Rune Axe: a spell charge (the lowest of levels 1-3 that has one) buys an attack whose
    /// every landed hit is a critical.</summary>
    private static void FightPrefix(CalcControllerProvider __instance, out Boost? __state)
    {
        __state = null;
        try
        {
            PlayerCharacterParameter? wielder = Wearer(__instance.attack, runeAxe);
            var charges = wielder?.CurrentMpCountList;
            if (wielder == null || charges == null)
            {
                return;
            }
            var left = new List<int>();
            for (int level = 1; level <= Rules.RuneAxeTopLevel; level++)
            {
                left.Add(charges.ContainsKey(level) ? charges[level] : 0);
            }
            int spend = Rules.RuneAxeChargeLevel(left);
            if (spend == 0)
            {
                return;
            }
            charges[spend] = charges[spend] - 1;
            __state = new Boost { Wielder = wielder, Accuracy = wielder.TemporaryAccuracyRate, Before = sureCritical };
            sureCritical = wielder.Pointer;
            Note($"rune axe: a level {spend} charge: every hit a critical");
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"gear: rune axe: {e}");
        }
    }

    /// <summary>FF1 PR's Regen, unused by its own game, gives a wearer who enters a battle knocked out their
    /// tenth of HP and leaves them lying. Dawn of Souls' Angel's Ring passes over anyone at 0 HP
    /// (ROM 0x0807CBA8 asks 0x08072C24).</summary>
    private static bool RegenPrefix(RegenerationConditionFunction __instance)
    {
        try
        {
            CharacterParameterBase? unit = __instance.BattleUnitData?.BattleUnitDataInfo?.Parameter;
            return unit == null || unit.CurrentHP > 0;
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"gear: regen: {e}");
            return true;
        }
    }

    private static void CriticalPostfix(PlayerCharacterParameter __instance, ref int __result)
    {
        if (sureCritical != IntPtr.Zero && __instance.Pointer == sureCritical)
        {
            __result = SureRate;
        }
    }

    /// <summary>The numbers an Orichalcum hit still has to show: the target's heal (0: its damage
    /// shows by itself) and the wielder's quarter.</summary>
    private readonly record struct Numbers(int Heal, int Drain, bool Undead);

    private static readonly Dictionary<IntPtr, Numbers> toShow = new();

    /// <summary>With the hit's own number Dawn of Souls shows the wielder's quarter, a heal's or a loss's, and
    /// over an undead target the heal (seen in the emulator, 2026-12-22): FF1 PR's own numbers, as here.</summary>
    private static void NumberPrefix(BattleBasicFunction __instance, BattleUnitData data, ref int value, ref HitType hitType)
    {
        try
        {
            CharacterParameterBase? hurt = toShow.Count == 0 ? null : data?.BattleUnitDataInfo?.Parameter;
            if (hurt == null || !toShow.Remove(hurt.Pointer, out Numbers n))
            {
                return;
            }
            BattleUnitData? wielder = __instance.battleActData?.AttackUnitData;
            if (Wearer(wielder?.BattleUnitDataInfo?.Parameter, orichalcum) == null)
            {
                return; // left from a hit whose number never came
            }
            if (n.Heal > 0)
            {
                value = n.Heal;
                hitType = HitType.Recovery;
            }
            if (wielder != null)
            {
                BattleUtility.CreateDamageView(wielder, n.Drain, !n.Undead, false);
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"gear: orichalcum's numbers: {e}");
        }
    }

    private static void FightPostfix(CalcControllerProvider __instance, ICalcResult __result, Boost? __state)
    {
        try
        {
            Undo(__state);
            if (__result == null)
            {
                return;
            }
            HitType hit = __result.GetHitType();
            if (hit != HitType.Hit && hit != HitType.Critical)
            {
                return;
            }
            if (FireImmune(__instance, __result, physical: true))
            {
                return;
            }
            // Elven Cloak: a hit on its wearer is cancelled one time in three; Dawn of Souls rolls it
            // after the Orichalcum's effect on its wielder, which stands (ROM 0x0807CD0C, 0x0807CB40)
            bool cancelled = Wearer(__instance.target, cloak) != null && Rules.CloakCancels(random.Next);
            int before = __result.GetValue(false);
            if (cancelled)
            {
                // SetStatus adds to the result's conditions (read in the game's code): the hit's
                // own (poison, paralysis...) are cleared first, or the cancelled hit would carry them
                __result.GetConditions()?.Clear();
                __result.SetStatus(0, HitType.Miss, 0, new Il2CppSystem.Collections.Generic.List<Condition>(), false);
                Note("elven cloak: a hit cancelled");
            }
            // Orichalcum: a quarter of the damage to its wielder; against undead the hit heals the
            // target instead (Dawn of Souls, ROM 0x0807CD0C) and the quarter is taken from the
            // wielder, never below 1 HP
            PlayerCharacterParameter? drainer = Wearer(__instance.attack, orichalcum);
            int damage = before;
            int drain = drainer == null ? 0 : Rules.OrichalcumDrain(damage);
            if (drainer != null && damage > 0)
            {
                var races = __instance.target?.ConfirmedRaceList();
                bool undead = races != null && races.Contains(undeadSpecies);
                var target = __instance.target;
                if (target != null)
                {
                    toShow[target.Pointer] = new Numbers(undead && !cancelled ? damage : 0, drain, undead);
                }
                if (undead && target != null && !cancelled)
                {
                    // FF1 PR's physical routine applies the value as damage whatever the hit type
                    // (a Recovery result still hurt: seen 2026-11-30), so the hit does 0 and the
                    // target gains the damage here
                    __result.GetConditions()?.Clear();
                    __result.SetStatus(0, HitType.Hit, __result.GetHitCount(), new Il2CppSystem.Collections.Generic.List<Condition>(), false);
                    int healed = Math.Min(target.ConfirmedMaxHp(), target.CurrentHP + damage);
                    Note($"orichalcum: the undead target healed {damage} ({target.CurrentHP} -> {healed})");
                    target.CurrentHP = healed;
                }
                int hp = undead
                    ? Math.Max(1, drainer.CurrentHP - drain)
                    : Math.Min(drainer.ConfirmedMaxHp(), drainer.CurrentHP + drain);
                Note($"orichalcum: {(undead ? "-" : "+")}{drain} HP ({drainer.CurrentHP} -> {hp})");
                drainer.CurrentHP = hp;
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"gear: attack: {e}");
        }
    }

    /// <summary>Red Jacket: fire (a fire spell or ability, or a fire attack) does its wearer no damage
    /// and gives no status; the result becomes a hit for 0.</summary>
    private static bool FireImmune(CalcControllerProvider c, ICalcResult result, bool physical)
    {
        if (jacket.Length == 0 || fireAttribute < 0 || Wearer(c.target, jacket) == null)
        {
            return false;
        }
        // a spell or ability by its own element; a physical attack by the attacker's (weapon, monster)
        bool fire = c.ability != null && c.ability.AttributeId == fireAttribute;
        var elements = physical ? c.attack?.ConfirmedActiveAttributeList() : null;
        fire = fire || (elements != null && elements.Contains(fireAttribute));
        if (!fire)
        {
            return false;
        }
        result.GetConditions()?.Clear();
        result.SetStatus(0, HitType.Zero, 0, new Il2CppSystem.Collections.Generic.List<Condition>(), false);
        Note("red jacket: fire does nothing");
        return true;
    }

    /// <summary>Sage's Staff: Holy cast by its wielder does one and a half times the damage; Red
    /// Jacket: fire does its wearer nothing.</summary>
    private static void MagicPostfix(CalcControllerProvider __instance, ICalcResult __result)
    {
        try
        {
            if (__result == null)
            {
                return;
            }
            if (Wearer(__instance.target, jacket) != null && FireImmune(__instance, __result, physical: false))
            {
                return;
            }
            if (__instance.ability == null || __instance.ability.Id != holyAbility || Wearer(__instance.attack, staff) == null)
            {
                return;
            }
            int damage = __result.GetValue(false);
            if (damage > 0 && __result.GetHitType() != HitType.Miss)
            {
                __result.SetValue(Rules.StaffHoly(damage));
                Note($"sage's staff: Holy {damage} -> {Rules.StaffHoly(damage)}");
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"gear: holy: {e}");
        }
    }
}
