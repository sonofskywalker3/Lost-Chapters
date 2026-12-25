using System;
using System.Collections.Generic;
using System.Linq;

namespace SoulOfChaos.Core;

/// <summary>Dawn of Souls' encounter rules (from the ROM, agreeing with HMS
/// Jayne), as pure functions of their random numbers.</summary>
public static class Rules
{

    /// <summary>A Plus item's raise (Dawn of Souls' item code): +1 half the time, +2 or +3 a quarter
    /// each. <paramref name="roll"/>(n) is a random number below n.</summary>
    public static int PlusAmount(Func<int, int> roll) => roll(4) switch
    {
        2 => 2,
        3 => 3,
        _ => 1,
    };

    public const int HpCap = 9999, ChargeCap = 9; // HpCap: the most damage or healing one hit does
    public const int MaxHp = 999; // a member's max HP at most, on Dawn of Souls and FF1 PR alike

    public const int StatCap = 99; // power, vitality, agility, INT and luck, on both
    public const int MpPerCharge = 5; // a Soma Drop: +5 max MP on Dawn of Souls, +1 charge a level here

    private const int KoCondition = 4, StoneCondition = 10; // condition.csv

    /// <summary>A member who is fallen or turned to stone, whom Dawn of Souls' stat raisers and tricksters pass by.</summary>
    public static bool OutOfAction(int hp, IReadOnlyList<int> conditions) =>
        hp <= 0 || conditions.Contains(KoCondition) || conditions.Contains(StoneCondition);

    /// <summary>How much of a raise fits under the cap (Dawn of Souls refuses a raiser at 99, 999 for max HP,
    /// ROM 0x08030BF4, and stops the raise there). <paramref name="own"/> is the whole stat without equipment.</summary>
    public static int RaiseWithin(int own, int amount, int cap) => Math.Max(0, Math.Min(amount, cap - own));

    /// <summary>The charges a level that Soma Drops have given, from the max MP they are saved as.</summary>
    public static int SomaCharges(int addedMaxMp) => Math.Max(0, addedMaxMp) / MpPerCharge;

    /// <summary>FF1 PR's max charges at a level with Soma Drops counted in. It holds the member's own charges
    /// (<paramref name="own"/>) to 9 and then adds what equipment and battle give, already in
    /// <paramref name="charges"/>; Soma Drops belong to the part held to 9.</summary>
    public static int WithSoma(int charges, int own, int addedMaxMp) =>
        charges + Math.Min(ChargeCap, own + SomaCharges(addedMaxMp)) - Math.Min(ChargeCap, own);

    /// <summary>Red Cap: max HP x 125 / 100 (Dawn of Souls), at most 999.</summary>
    public static int RedCapHp(int maxHp) => Math.Min(MaxHp, maxHp * 125 / 100);

    /// <summary>Sage's Mitre: +10% MP on Dawn of Souls; FF1 PR counts spell charges, so +10% of
    /// a level's charges, rounded (5-9 charges gain 1), within the cap.</summary>
    public static int MitreCharges(int charges) => Math.Min(ChargeCap, (charges * 11 + 5) / 10);

    /// <summary>Ultima Weapon: in the attack, its power is (max HP / 10) x HP / max HP (Dawn of Souls, in
    /// that order of rounding) in place of its row's attack.</summary>
    public static int UltimaAttack(int attack, int rowAttack, int currentHp, int maxHp) =>
        attack - rowAttack + (maxHp > 0 ? maxHp / 10 * currentHp / maxHp : 0);
    public const int RuneAxeTopLevel = 3;
    private const int CloakOneIn = 3, DrainDivisor = 4;

    /// <summary>Rune Axe: Dawn of Souls spends 25 MP for an attack that hits and is a critical. FF1 PR
    /// counts spell charges, so the axe spends one: from the lowest of spell levels
    /// 1-3 that has a charge left; 0 when those three are empty (the axe is then a plain axe, as with
    /// less than 25 MP), whatever the higher levels hold. <paramref name="charges"/>[0] is level 1's.</summary>
    public static int RuneAxeChargeLevel(IReadOnlyList<int> charges)
    {
        for (int level = 1; level <= Math.Min(RuneAxeTopLevel, charges.Count); level++)
        {
            if (charges[level - 1] > 0)
            {
                return level;
            }
        }
        return 0;
    }

    /// <summary>Elven Cloak: a hit on its wearer is cancelled one time in three.
    /// <paramref name="roll"/>(n) is a random number below n.</summary>
    public static bool CloakCancels(Func<int, int> roll) => roll(CloakOneIn) == 0;

    /// <summary>Orichalcum: a quarter of the damage done goes to its wielder (taken from the wielder
    /// instead when the target is undead).</summary>
    public static int OrichalcumDrain(int damage) => damage / DrainDivisor;

    /// <summary>Sage's Staff: Holy does one and a half times its damage, within the PR's cap.</summary>
    public static int StaffHoly(int damage) => Math.Min(HpCap, damage * 3 / 2);

    /// <summary>A fixed-damage ability (Dawn of Souls' spell type 23: Excalipur does 1): its value when
    /// the ability is in <paramref name="table"/>, FF1 PR made a result and did not miss the target for
    /// what it is; null leaves FF1 PR's result alone. Dawn of Souls never strikes a dead or stone target
    /// with a single-target spell (0x080797F8 picks another), so FF1 PR's own miss on one stands.</summary>
    public static int? FixedDamage(IReadOnlyDictionary<int, int> table, int? abilityId, bool hasResult, bool targetIsMissed) =>
        hasResult && !targetIsMissed && abilityId is int id && table.TryGetValue(id, out int value) ? value : null;
}
