using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.Json.Nodes;
using SoulOfChaos.Core;
using Xunit;

public class IdMigrationTests
{
    // a potion of the mod's (content 9), a sword (311) and a monster (130) with a copy of the game's (197)
    private static readonly IdPlan Plan = IdPlan.Parse("""
        {"layout_flag": 599, "moved_flag": 598, "visit_variable": 13,
         "contents": [[9, 20008, "POTION"], [311, 20103, "SWORD"]], "conditions": [[34, 20000]],
         "monsters": [[130, 20128, "BEAST"], [197, 20060, "WOLF"]]}
        """);

    private static readonly JsonSerializerOptions AsTheGame = new() { Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping };

    private const int GameSword = 63, GamePotion = 2, Inside = 2;

    private static string? Mine(int id) => id switch { 20008 => "POTION", 20103 => "SWORD", _ => null };

    private static JsonObject List(params JsonNode[] items) => new() { ["target"] = new JsonArray(items) };
    private static string Thing(int content, int count = 1) => new JsonObject { ["contentId"] = content, ["count"] = count }.ToJsonString(AsTheGame);

    /// <summary>A save as FF1 PR writes it: lists are JSON in a string.</summary>
    private static string User(int[] bag, int worn, int condition = 0)
    {
        var gear = new JsonObject { ["keys"] = new JsonArray(1), ["values"] = new JsonArray(Thing(worn)) };
        var member = new JsonObject
        {
            ["id"] = 311, // not a content id
            ["name"] = "Ändii",
            ["equipmentList"] = gear.ToJsonString(AsTheGame),
            ["parameter"] = new JsonObject { ["currentConditionList"] = List(condition).ToJsonString(AsTheGame), ["hp"] = 34 }.ToJsonString(AsTheGame),
        };
        return new JsonObject
        {
            ["normalOwnedItemList"] = List(bag.Select(c => (JsonNode)Thing(c, 9)).ToArray()).ToJsonString(AsTheGame),
            ["normalOwnedItemSortIdList"] = List(bag.Select(c => (JsonNode)c).ToArray()).ToJsonString(AsTheGame),
            ["warehouseItemList"] = List(Thing(bag[0], 3)).ToJsonString(AsTheGame),
            ["ownedCharacterList"] = List(member.ToJsonString(AsTheGame)).ToJsonString(AsTheGame),
            ["owendGil"] = 311,
        }.ToJsonString(AsTheGame);
    }

    private static string Storage(int visit, params int[] flags)
    {
        var words = new uint[32];
        words[598 / 32] = 1u << 31; // the words have no sign
        foreach (int f in flags)
        {
            words[f / 32] |= 1u << (f % 32);
        }
        var variables = new int[16];
        variables[13] = visit;
        variables[14] = 311;
        return new JsonObject
        {
            ["scenario"] = new JsonArray(words.Select(w => (JsonNode)w).ToArray()),
            ["global"] = new JsonArray(variables.Select(v => (JsonNode)v).ToArray()),
        }.ToJsonString(AsTheGame);
    }

    [Fact]
    public void An_old_save_keeps_its_things_in_the_bag_the_storehouse_and_on_the_party_mid_dungeon()
    {
        string storage = Storage(Inside, 599);
        MovedSave r = IdMigration.Run(User(new[] { 9, GamePotion, 311 }, worn: 311, condition: 34), storage, Plan, Mine);
        Assert.Equal(IdResult.Moved, r.Result);
        Assert.Equal(new[] { 9, 311 }, r.Contents);
        // nothing else in the save changed: not the gil, a character's id, its HP or the visit
        Assert.Equal(User(new[] { 20008, GamePotion, 20103 }, worn: 20103, condition: 20000), r.User);
        Assert.Equal(Storage(Inside, 599, 598), r.Storage);
    }

    [Fact]
    public void A_save_already_moved_is_left_alone()
    {
        MovedSave once = IdMigration.Run(User(new[] { 9 }, 311), Storage(Inside, 599), Plan, Mine);
        MovedSave twice = IdMigration.Run(once.User, once.Storage, Plan, Mine);
        Assert.Equal((IdResult.AlreadyNew, once.User, once.Storage), (twice.Result, twice.User, twice.Storage));
        // an old id that came into the save later is another mod's
        Assert.Equal(IdResult.AlreadyNew, IdMigration.Run(User(new[] { 9 }, 311), once.Storage, Plan, Mine).Result);
    }

    [Theory]
    [InlineData(false)] // a new game, or one from before the mod
    [InlineData(true)] // 0.1.x marks its flag layout in any save it loads: no sign of a visit
    public void Another_mods_thing_on_an_old_id_stays_in_a_save_that_never_visited(bool loadedWithTheMod)
    {
        string user = User(new[] { 9, 311 }, 311), storage = loadedWithTheMod ? Storage(0, 599) : Storage(0);
        MovedSave r = IdMigration.Run(user, storage, Plan, Mine);
        Assert.Equal((IdResult.NeverVisited, user, storage), (r.Result, r.User, r.Storage));
    }

    [Fact]
    public void A_save_with_none_of_the_mods_things_is_marked_and_its_texts_stay_letter_for_letter()
    {
        string user = User(new[] { GamePotion }, GameSword);
        MovedSave r = IdMigration.Run(user, Storage(Inside), Plan, Mine);
        Assert.Equal((IdResult.Moved, 0), (r.Result, r.Contents.Count));
        Assert.Same(user, r.User);
    }

    [Theory]
    [InlineData(null)] // the row is not there: a build without it, or the tables are not loaded
    [InlineData("SOMEONE_ELSES")] // another mod's row on the new id
    public void Nothing_moves_when_a_new_row_is_not_the_mods(string? swordRow)
    {
        string user = User(new[] { 9 }, 311), storage = Storage(Inside, 599);
        MovedSave r = IdMigration.Run(user, storage, Plan, id => id == 20103 ? swordRow : Mine(id));
        Assert.Equal((IdResult.RowsMissing, user, storage), (r.Result, r.User, r.Storage));
        Assert.Equal(new[] { 311 }, r.Contents);
        // the next load, with the rows there, does it
        Assert.Equal(IdResult.Moved, IdMigration.Run(r.User, r.Storage, Plan, Mine).Result);
    }

    private sealed class Bits : IFlagBits
    {
        private readonly uint[] words;
        internal Bits(string storage) => words = JsonNode.Parse(storage)!["scenario"]!.AsArray().Select(w => (uint)w!).ToArray();
        public int Scenario(int bit) => (int)(words[bit / 32] >> (bit % 32)) & 1;
        public void SetScenario(int bit, int value) =>
            words[bit / 32] = value != 0 ? words[bit / 32] | (1u << (bit % 32)) : words[bit / 32] & ~(1u << (bit % 32));
        public int Treasure(int bit) => 0;
        public void SetTreasure(int bit, int value) { }
        public void RepairTreasure(int bit, int value) { }
    }

    [Fact]
    public void A_save_from_before_the_flags_moved_gets_both_the_ids_first()
    {
        var flags = new MigrationPlan(599, Enumerable.Range(800, 224).Select(b => (b, b - 300)).ToList(), 901, 927,
            new List<(int, int)>(), new List<(int, int)>(), new List<int>());
        MovedSave r = IdMigration.Run(User(new[] { 9 }, 311), Storage(Inside, 800), Plan, Mine);
        Assert.Equal(IdResult.Moved, r.Result);
        var bits = new Bits(r.Storage);
        Assert.Equal(MigrationResult.Moved, FlagMigration.Run(bits, flags, onVisitFloor: true));
        Assert.Equal((1, 0, 1, 1), (bits.Scenario(500), bits.Scenario(800), bits.Scenario(599), bits.Scenario(598)));
    }

    [Fact]
    public void A_bestiary_count_moves_only_from_an_id_no_monster_has_to_the_mods_own()
    {
        string? Names(int id) => id switch { 20128 => "BEAST", 20060 => "WOLF", _ => null };
        List<int> Moved(Func<int, bool> counts, Func<int, string?> names) => IdMigration.CountsToMove(Plan, counts, names).Select(m => m.Old).ToList();
        Assert.Equal(new[] { 130 }, Moved(id => id == 130, Names));
        Assert.Empty(Moved(id => id == 20128, Names)); // moved already
        Assert.Equal(new[] { 197 }, Moved(_ => true, id => id == 130 ? "ANOTHER_MODS" : Names(id)));
        Assert.Empty(Moved(_ => true, _ => null)); // the mod's monsters are not there
    }
}
