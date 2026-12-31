using System;
using System.Linq;
using System.Reflection;
using System.Collections.Generic;
using SoulOfChaos.Core;
using Xunit;

namespace SoulOfChaos.Tests;

public class RulesTests
{
    [Fact]
    public void ATrialTemplateTakesEachKindsNameAndCountInOrder()
    {
        var items = new[] { ("Green Dragon", 2), ("Black Dragon", 1) };
        Assert.Equal("Left:\\nGreen Dragon: 2\\nBlack Dragon: 1", TrialText.Fill("Left:\\n%s: %d\\n%s: %d", items));
    }

    [Theory]
    [InlineData(new[] { 2, 0, 1 }, "L2:\\nRed: 2\\nBlue: 1")] // the template for the kinds still owed
    [InlineData(new[] { 0, 3, 0 }, "L1:\\nGreen: 3")]
    [InlineData(new[] { 0, 0, 0 }, "Ask:\\nRed: 2\\nGreen: 3\\nBlue: 1")] // none left: his first line, filled
    public void BahamutsLeftLineNeverShowsAPlaceholder(int[] left, string expected)
    {
        // C101: the line once showed raw "%s: %d" (no quota rolled); whatever is left, every slot is filled
        var quota = new[] { ("Red", 2), ("Green", 3), ("Blue", 1) };
        string got = TrialText.LeftLine(
            "L3:\\n%s: %d\\n%s: %d\\n%s: %d", "L2:\\n%s: %d\\n%s: %d", "L1:\\n%s: %d",
            "Ask:\\n%s: %d\\n%s: %d\\n%s: %d", quota, left);
        Assert.Equal(expected, got);
        Assert.False(TrialText.HasPlaceholder(got));
    }

    [Fact]
    public void ALineWithNothingToFillLosesItsPlaceholderLines()
    {
        Assert.Equal("Left:", TrialText.WithoutPlaceholders("Left:\\n%s: %d\\n%s: %d"));
        Assert.Equal("That's it.", TrialText.WithoutPlaceholders("That's it.\n%2d right"));
        Assert.Equal("Go.<P>\\nBye.", TrialText.WithoutPlaceholders("Go.\\n%s: %d<P>\\nBye."));
    }

    [Fact]
    public void APlusItemRaisesByOneHalfTheTime()
    {
        Assert.Equal(new[] { 1, 1, 2, 3 }, new[] { 0, 1, 2, 3 }.Select(r => Rules.PlusAmount(_ => r)).ToArray());
    }

    [Theory]
    [InlineData(35, 10, Rules.MaxHp, 10)]
    [InlineData(995, 10, Rules.MaxHp, 4)]  // stops at the cap
    [InlineData(98, 3, Rules.StatCap, 1)]
    [InlineData(99, 3, Rules.StatCap, 0)]
    [InlineData(104, 3, Rules.StatCap, 0)] // levels may have gone past it: nothing is taken away
    public void ARaiseStopsAtTheWholeStatsCap(int own, int amount, int cap, int expected)
    {
        Assert.Equal(expected, Rules.RaiseWithin(own, amount, cap));
    }

    [Theory]
    [InlineData(4, 4, 0, 4)]    // none drunk
    [InlineData(4, 4, 10, 6)]   // two drunk
    [InlineData(8, 8, 15, 9)]   // held to 9
    [InlineData(9, 12, 15, 9)]  // own charges already past it
    [InlineData(11, 9, 15, 11)] // what battle adds on top stays
    [InlineData(6, 4, 5, 7)]
    public void SomaDropsCountInTheChargesHeldToNine(int charges, int own, int addedMaxMp, int expected)
    {
        Assert.Equal(expected, Rules.WithSoma(charges, own, addedMaxMp));
    }

    [Theory]
    [InlineData(0, new int[0], true)]
    [InlineData(20, new[] { 4 }, true)]   // fallen
    [InlineData(20, new[] { 8, 10 }, true)] // blind and stone
    [InlineData(20, new[] { 8 }, false)]  // blind only
    [InlineData(1, new int[0], false)]
    public void TheFallenAndTheStonedArePassedBy(int hp, int[] conditions, bool expected)
    {
        Assert.Equal(expected, Rules.OutOfAction(hp, conditions));
    }

    [Fact]
    public void TheSagesLineTakesRightThenLeft()
    {
        Assert.Equal("I see 4 here and 7 there.", TrialText.Numbers("I see %2d here and %d there.", 4, 7));
    }

    [Fact]
    public void GearEffectsFollowDawnOfSouls()
    {
        Assert.Equal(625, Rules.RedCapHp(500));
        Assert.Equal(Rules.MaxHp, Rules.RedCapHp(900)); // 1125, held to 999
        Assert.Equal(4, Rules.MitreCharges(4)); // 10% of 4 rounds to nothing
        Assert.Equal(6, Rules.MitreCharges(5));
        Assert.Equal(Rules.ChargeCap, Rules.MitreCharges(9));
        // attack 150 with a 100-power Ultima Weapon at 500 of 999 HP: 50 + 99 * 500 / 999 = 50 + 49
        Assert.Equal(99, Rules.UltimaAttack(150, 100, 500, 999));
    }
    [Theory]
    [InlineData(new[] { 2, 2, 1, 0, 0, 0, 0, 0 }, 1)] // the lowest level first
    [InlineData(new[] { 0, 0, 1, 9, 9, 9, 9, 9 }, 3)]
    [InlineData(new[] { 0, 0, 0, 9, 9, 9, 9, 9 }, 0)] // levels 1-3 empty: no more sure criticals
    [InlineData(new int[0], 0)]                       // a Warrior: a plain axe
    public void TheRuneAxeSpendsAChargeFromTheLowestOfLevels1To3(int[] charges, int level)
    {
        Assert.Equal(level, Rules.RuneAxeChargeLevel(charges));
    }

    [Theory]
    [InlineData(104, true, false, 1)]     // Excalipur on a member who can be struck: exactly 1
    [InlineData(104, true, true, null)]   // a dead or stone target: the game's own miss stands
    [InlineData(7, true, false, null)]    // any other ability: the game's own result
    [InlineData(104, false, false, null)] // no result to change
    [InlineData(null, true, false, null)] // no ability
    public void AFixedDamageAbilityStrikesOnlyATargetTheGameDidNotMiss(int? ability, bool hasResult, bool missed, int? expected)
    {
        var table = new Dictionary<int, int> { [104] = 1 };
        Assert.Equal(expected, Rules.FixedDamage(table, ability, hasResult, missed));
    }

    [Fact]
    public void TheOtherGearEffectsFollowDawnOfSoulsNumbers()
    {
        int asked = 0;
        Assert.True(Rules.CloakCancels(n => { asked = n; return 0; }));
        Assert.False(Rules.CloakCancels(_ => 1));
        Assert.Equal(3, asked); // one hit in three
        Assert.Equal(25, Rules.OrichalcumDrain(103));
        Assert.Equal(150, Rules.StaffHoly(100));
        Assert.Equal(Rules.HpCap, Rules.StaffHoly(9000));
    }

    // stand-ins for one method of the game in three of its versions
    private static void Areas(List<int> areas, bool named) { }
    private static void MapsAndAreas(List<string> maps, List<int> areas, bool named) { }
    private static void Unknown(List<int> areas, long unknown) { }

    [Theory]
    [InlineData(nameof(Areas), "areas,True")]
    [InlineData(nameof(MapsAndAreas), "maps,areas,True")]
    [InlineData(nameof(Unknown), null)] // asks for what nobody can give: not called
    public void AMethodOfTheGameIsGivenWhatThisVersionOfItAsksFor(string method, string? expected)
    {
        var names = new Dictionary<object, string>();
        object Named(object value, string name) { names[value] = name; return value; }
        var values = new Dictionary<Type, Func<object?>>
        {
            [typeof(List<string>)] = () => Named(new List<string>(), "maps"),
            [typeof(List<int>)] = () => Named(new List<int>(), "areas"),
            [typeof(bool)] = () => true,
        };
        object?[]? got = GameFit.Arguments(typeof(RulesTests).GetMethod(method, BindingFlags.NonPublic | BindingFlags.Static)!, values);
        Assert.Equal(expected, got == null ? null : string.Join(",", got.Select(a => names.TryGetValue(a!, out string? n) ? n : a!.ToString())));
    }

    [Fact]
    public void NothingOfThisCodeIsUnfitForTheClassesItWasBuiltWith() =>
        Assert.Empty(GameFit.Unfit(new[] { typeof(GameFit), typeof(PlaceLogic), typeof(Func<int>) }));
}
