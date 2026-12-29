using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json.Nodes;
using FfprShared;
using SaveRescue.Core;
using Xunit;

public class SaveEditTests
{
    private const int Potion = 2, Sword = 63, ModSword = 300, ModItem = 311, ModMap = 922, ModCondition = 34;
    private const uint HighBit = 1u << 31; // the game's flag words have no sign
    private const int EmptyHand = 62, EmptyShield = 130;

    /// <summary>The unmodded game: maps under 900 and contents under 300.</summary>
    private sealed class Unmodded : IGameTables
    {
        public bool HasContent(int id) => id < 300;
        public bool HasMap(int id) => id < 900;
        public bool HasCondition(int id) => id < ModCondition;
    }

    private sealed class Modded : IGameTables
    {
        public bool HasContent(int id) => true;
        public bool HasMap(int id) => true;
        public bool HasCondition(int id) => true;
    }

    private static string List(IEnumerable<string> items) =>
        new JsonObject { ["target"] = new JsonArray(items.Select(i => (JsonNode)i).ToArray()) }.ToJsonString();

    private static string Item(int id, int count) => $"{{\"contentId\":{id},\"count\":{count}}}";

    private static string Vehicle(int id, int map, int x = 1000, int y = 1000) =>
        $"{{\"position\":{{\"x\":{x}.0,\"y\":{y}.0,\"z\":0.0}},\"direction\":4,\"id\":{id},\"mapId\":{map},\"enable\":true,\"timeStampTicks\":639335675608230701}}";

    private static string Member(int hand, params int[] conditions)
    {
        var has = new JsonObject { ["target"] = new JsonArray(conditions.Select(i => (JsonNode)i).ToArray()) };
        var parameter = new JsonObject { ["currentHP"] = 35, ["currentConditionList"] = has.ToJsonString() };
        var worn = new JsonObject { ["keys"] = new JsonArray(1, 2), ["values"] = new JsonArray(Item(hand, 1), Item(EmptyShield, 9)) };
        return new JsonObject
        {
            ["name"] = "Ändii", ["parameter"] = parameter.ToJsonString(), ["equipmentList"] = worn.ToJsonString(),
        }.ToJsonString();
    }

    private static SaveTexts Save(
        int map = 1, string waysBack = "", string area = "MSG_MAP_NAME_01", int hand = Sword, int parked = 0,
        string? ship = null, params int[] bag)
    {
        var user = new JsonObject
        {
            ["ownedCharacterList"] = List(new[] { Member(hand) }),
            ["owendGil"] = 10842,
            ["playTime"] = 7691.2613532897085,
            ["normalOwnedItemList"] = List(new[] { EmptyHand, EmptyShield, Potion }.Concat(bag).Select(i => Item(i, 5))),
            ["importantOwendItemList"] = List(Array.Empty<string>()),
            ["warehouseItemList"] = List(Array.Empty<string>()),
            ["normalOwnedItemSortIdList"] = new JsonObject { ["target"] = new JsonArray(bag.Select(i => (JsonNode)i).ToArray()) }.ToJsonString(),
            ["currentArea"] = area,
            ["currentLocation"] = "MSG_FLOOR",
            ["ownedTransportationList"] = List(new[] { Vehicle(3, 1, 71, 152), ship ?? Vehicle(4, -1) }),
        };
        var mapData = new JsonObject
        {
            ["mapId"] = map, ["pointIn"] = -1, ["transportationId"] = 1, ["carryingHoverShip"] = false,
            ["playerEntity"] = "{\"position\":{\"x\":55.0,\"y\":41.0,\"z\":149.0},\"direction\":1}", ["companionEntity"] = "",
            ["gpsData"] = "{\"mapId\":991,\"areaId\":901,\"gpsId\":1,\"width\":110,\"height\":90}",
            ["subtractSteps"] = 316, ["telepoCacheData"] = waysBack, ["timerData"] = "",
        };
        var scenario = new uint[128];
        scenario[661 / 32] = ((uint)parked << (661 % 32)) | HighBit;
        var storage = new JsonObject { ["scenario"] = new JsonArray(scenario.Select(w => (JsonNode)w).ToArray()), ["global"] = new JsonArray(4) };
        return new SaveTexts(user.ToJsonString(), mapData.ToJsonString(), storage.ToJsonString());
    }

    private static JsonObject Parse(string text) => JsonNode.Parse(text)!.AsObject();
    private static JsonObject In(JsonObject o, string name) => Parse(o[name]!.GetValue<string>());
    private static List<int> Ids(JsonObject user, string list) =>
        In(user, list)["target"]!.AsArray().Select(i => Parse(i!.GetValue<string>())["contentId"]!.GetValue<int>()).ToList();
    private static JsonObject Ship(Rescued r) =>
        In(Parse(r.Texts.User), "ownedTransportationList")["target"]!.AsArray().Select(v => Parse(v!.GetValue<string>())).Single(v => (int)v["id"]! == 4);

    [Fact]
    public void A_save_the_game_knows_all_of_is_left_alone()
    {
        Assert.Null(SaveEdit.Rescue(Save(waysBack: "1-12"), new Unmodded()));
        Assert.Null(SaveEdit.Rescue(Save(map: ModMap, waysBack: "1-901", hand: ModSword, bag: ModItem), new Modded()));
    }

    [Fact]
    public void Unknown_items_leave_the_bag_and_the_rest_of_the_save_stays()
    {
        SaveTexts save = Save(bag: new[] { ModItem, 5 });
        Rescued r = SaveEdit.Rescue(save, new Unmodded())!;
        JsonObject user = Parse(r.Texts.User);
        Assert.Equal(new[] { EmptyHand, EmptyShield, Potion, 5 }, Ids(user, "normalOwnedItemList"));
        Assert.Equal("{\"target\":[5]}", user["normalOwnedItemSortIdList"]!.GetValue<string>());
        Assert.Equal((0, ModItem), (r.MovedFrom, Assert.Single(r.Removed)));
        Assert.Equal(save.Storage, r.Texts.Storage);
        Assert.Equal((1, 316), ((int)Parse(r.Texts.Map)["mapId"]!, (int)Parse(r.Texts.Map)["subtractSteps"]!));
        JsonObject before = Parse(save.User);
        foreach (string same in new[] { "ownedCharacterList", "owendGil", "playTime", "ownedTransportationList", "currentLocation" })
        {
            Assert.Equal(before[same]!.ToJsonString(), user[same]!.ToJsonString());
        }
    }

    [Fact]
    public void Worn_mod_gear_becomes_the_empty_hand_of_the_bag()
    {
        Rescued r = SaveEdit.Rescue(Save(hand: ModSword, bag: ModSword), new Unmodded())!;
        JsonObject member = Parse(In(Parse(r.Texts.User), "ownedCharacterList")["target"]![0]!.GetValue<string>());
        Assert.Equal(new[] { Item(EmptyHand, 5), Item(EmptyShield, 9) }, In(member, "equipmentList")["values"]!.AsArray().Select(v => v!.GetValue<string>()));
        Assert.Equal("Ändii", member["name"]!.GetValue<string>());
    }

    [Fact]
    public void A_condition_the_game_has_no_row_for_leaves_the_character_and_the_others_stay()
    {
        SaveTexts save = Save();
        JsonObject user = Parse(save.User);
        user["ownedCharacterList"] = List(new[] { Member(Sword, 3, ModCondition), Member(Sword, 3) });
        save = save with { User = user.ToJsonString() };
        Rescued r = SaveEdit.Rescue(save, new Unmodded())!;
        JsonArray party = In(Parse(r.Texts.User), "ownedCharacterList")["target"]!.AsArray();
        JsonObject[] parameters = party.Select(m => In(Parse(m!.GetValue<string>()), "parameter")).ToArray();
        Assert.All(parameters, p => Assert.Equal(("{\"target\":[3]}", 35), ((string)p["currentConditionList"]!, (int)p["currentHP"]!)));
        Assert.Empty(r.Removed);
        Assert.Null(SaveEdit.Rescue(save, new Modded()));
    }

    [Theory]
    [InlineData("1-900", "", 0, 127, 135, 1)]
    [InlineData("1-901", "", 0, 88, 54, 1)]
    [InlineData("1-902", "", 1, 91, 156, 4)]
    [InlineData("1-903/1-903", "", 0, 197, 173, 2)]
    [InlineData("", "MSG_MAP_NAME_SOC_04", 0, 197, 173, 2)] // no way back kept: the dungeon's name
    [InlineData("1-902", "", 0, 145, 155, 1)]               // no ship waits at sea: Cornelia
    [InlineData("", "", 0, 145, 155, 1)]
    public void A_party_on_an_unknown_map_stands_outside_its_dungeon(string waysBack, string area, int parked, int x, int y, int vehicle)
    {
        Rescued r = SaveEdit.Rescue(Save(map: ModMap, waysBack: waysBack, area: area, parked: parked), new Unmodded())!;
        JsonObject map = Parse(r.Texts.Map), place = In(map, "playerEntity")["position"]!.AsObject();
        Assert.Equal((ModMap, 1, vehicle), (r.MovedFrom, (int)map["mapId"]!, (int)map["transportationId"]!));
        Assert.Equal((x, y), ((int)(double)place["x"]!, (int)(double)place["y"]!));
        Assert.Equal(("", 1), ((string)map["telepoCacheData"]!, (int)In(map, "gpsData")["mapId"]!));
        Assert.Equal(("MSG_MAP_NAME_01", ""), ((string)Parse(r.Texts.User)["currentArea"]!, (string)Parse(r.Texts.User)["currentLocation"]!));
        // the ship is the party's again only where it waited, and only that flag goes
        Assert.Equal(vehicle == 4 ? 1 : -1, (int)Ship(r)["mapId"]!);
        Assert.Equal(HighBit, (uint)Parse(r.Texts.Storage)["scenario"]![661 / 32]!);
    }

    [Fact]
    public void A_ship_left_on_an_unknown_map_waits_at_sea()
    {
        JsonObject ship = Ship(SaveEdit.Rescue(Save(ship: Vehicle(4, 929, 28, 41)), new Unmodded())!);
        Assert.Equal((1, 91.0, 156.0), ((int)ship["mapId"]!, (double)ship["position"]!["x"]!, (double)ship["position"]!["y"]!));
    }

    [Fact]
    public void Monsters_come_again_after_a_floor_cell_without_battles()
    {
        SaveTexts save = Save(map: ModMap);
        save = save with { Map = save.Map.Replace("316", "1000000") };
        JsonObject map = Parse(SaveEdit.Rescue(save, new Unmodded())!.Texts.Map);
        Assert.InRange((int)map["subtractSteps"]!, 1, 1000);
        Assert.Null(SaveEdit.Rescue(save, new Modded())); // the mod takes it back itself
    }

    [Fact]
    public void A_stale_way_back_is_dropped_without_a_message()
    {
        Rescued r = SaveEdit.Rescue(Save(waysBack: "1-903/922-4/1-12"), new Unmodded())!;
        Assert.Equal("1-12", (string)Parse(r.Texts.Map)["telepoCacheData"]!);
        var a = new Announcement();
        a.Loaded(r.Texts.Map);
        Assert.Null(a.Take());
    }

    [Fact]
    public void The_message_comes_once_and_only_for_the_changed_save_that_is_loaded()
    {
        SaveTexts clean = Save();
        Rescued r = SaveEdit.Rescue(Save(map: ModMap, bag: ModItem), new Unmodded())!;
        var a = new Announcement();
        a.Loaded(clean.Map);
        Assert.Null(a.Take());
        a.Loaded(r.Texts.Map);
        Assert.NotNull(a.Take());
        Assert.Null(a.Take());
    }

    [Theory]
    [InlineData(MessageLanguage.De, "Spielstand")]
    [InlineData(MessageLanguage.Ja, "セーブデータ")]
    [InlineData(MessageLanguage.En, "save")]
    [InlineData(7, "save")] // Korean: not written, so English
    public void The_message_is_in_the_games_language_or_in_English(int language, string word)
    {
        var a = new Announcement();
        a.Loaded("{\"saveRescue\":\"moved removed\"}");
        Assert.Contains(word, a.Take(language));
    }
}
