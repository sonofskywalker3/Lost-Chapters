using System.Collections.Generic;
using SoulOfChaos.Core;
using Xunit;

public class FlagMigrationTests
{
    private sealed class Bits : IFlagBits
    {
        public readonly Dictionary<int, int> S = new(), T = new();
        public int Scenario(int bit) => S.GetValueOrDefault(bit);
        public void SetScenario(int bit, int value) => S[bit] = value;
        public int Treasure(int bit) => T.GetValueOrDefault(bit);
        public void SetTreasure(int bit, int value) => T[bit] = value;
        public void RepairTreasure(int bit, int value) => T[bit] = value;
    }

    // old 800-802 -> 500-502, of which old 801 is also a place flag; chests old 513-514 -> 521-522;
    // treasure 513 repaired from story flag 26, 514 always set; Whisperwind's old chests 521
    private static readonly MigrationPlan Plan = new(
        599,
        new List<(int, int)> { (800, 500), (801, 501), (802, 502) },
        801,
        801,
        new List<(int, int)> { (514, 522), (513, 521) },
        new List<(int, int)> { (513, 26), (514, FlagMigration.Always) },
        new List<int> { 521 }
    );

    [Fact]
    public void An_old_save_moves_its_own_bits_and_keeps_the_games_place_flag()
    {
        var b = new Bits();
        b.S[800] = 1;
        b.S[801] = 1; // a place the party visited
        Assert.Equal(MigrationResult.Moved, FlagMigration.Run(b, Plan, onVisitFloor: false));
        Assert.Equal((1, 0), (b.Scenario(500), b.Scenario(800)));
        Assert.Equal((0, 1), (b.Scenario(501), b.Scenario(801)));
        Assert.Equal(1, b.Scenario(599));
        // once moved, never again
        b.S[800] = 1;
        Assert.Equal(MigrationResult.AlreadyNew, FlagMigration.Run(b, Plan, onVisitFloor: false));
        Assert.Equal(1, b.Scenario(800));
    }

    [Fact]
    public void On_a_visit_floor_the_shared_bits_and_chests_are_the_mods_and_whisperwind_damage_is_repaired()
    {
        var b = new Bits();
        b.S[801] = 1; // a boss beaten this visit
        b.S[26] = 0; // no warp cube yet
        b.T[513] = 1; // a chest opened this visit, on the game's warp cube bit
        b.T[521] = 1; // a Whisperwind chest: an old-layout Whisperwind visit ran
        b.S[502] = 1; // set by the new build before this load: kept
        Assert.Equal(MigrationResult.Moved, FlagMigration.Run(b, Plan, onVisitFloor: true));
        Assert.Equal(1, b.Scenario(501));
        Assert.Equal(1, b.Scenario(502));
        Assert.Equal((1, 0, 1), (b.Treasure(521), b.Treasure(513), b.Treasure(514)));
    }

    [Fact]
    public void A_save_that_never_held_the_old_flags_is_marked_and_not_called_an_old_one()
    {
        var b = new Bits();
        b.S[801] = 1; // a place the party visited: the game's flag
        b.T[514] = 1; // the game's own treasure bit
        Assert.Equal(MigrationResult.NothingToMove, FlagMigration.Run(b, Plan, onVisitFloor: false));
        Assert.Equal((1, 1, 1), (b.Scenario(599), b.Scenario(801), b.Treasure(514)));
        Assert.Equal(MigrationResult.AlreadyNew, FlagMigration.Run(b, Plan, onVisitFloor: false));
    }

    // the plugin's writes refuse FF1 PR's own state (ModStorage.Set): the vehicles' release flags among it
    [Theory]
    [InlineData(StoreKind.Treasure, 517, true)]   // the ship
    [InlineData(StoreKind.Treasure, 518, true)]   // the airship
    [InlineData(StoreKind.Treasure, 255, true)]
    [InlineData(StoreKind.Treasure, 764, true)]
    [InlineData(StoreKind.Treasure, 521, false)]  // the mod's chests
    [InlineData(StoreKind.Scenario, 27, true)]
    [InlineData(StoreKind.Scenario, 901, true)]   // a place flag
    [InlineData(StoreKind.Scenario, 599, false)]  // the mod's layout flag
    [InlineData(StoreKind.Variable, 5, true)]     // the Colosseum's
    [InlineData(StoreKind.Variable, 7, false)]    // the small-world stay's
    public void FF1PRsOwnStateIsRefusedAndTheModsIsNot(StoreKind kind, int index, bool refused) =>
        Assert.Equal(refused, BaseState.IsBase(kind, index));
}
