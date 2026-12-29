using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace SaveRescue.Core;

/// <summary>What of the game's own tables a save can name: a row the running game has, or none.</summary>
public interface IGameTables
{
    bool HasContent(int id);
    bool HasMap(int id);
    bool HasCondition(int id);
}

/// <summary>A save file's three texts as the game keeps them (SaveSlotData's userData, mapData, dataStorage).</summary>
public sealed record SaveTexts(string User, string Map, string Storage);

/// <summary>A save made fit for the running game, and what was done to it.</summary>
/// <param name="MovedFrom">The map the party was on, or 0 when it was not moved.</param>
/// <param name="Removed">The content ids taken out of the bag and off the party.</param>
public sealed record Rescued(SaveTexts Texts, int MovedFrom, IReadOnlyCollection<int> Removed);

/// <summary>
/// A save that names a mod's maps, items or gear cannot be loaded by a game without the mod: it stays at "Now
/// Loading", and one condition the game has no row for stops the whole list of saves from opening. Here such
/// a save is changed, in memory, into one the game can load: a party on a map the game has
/// no row for stands outside that dungeon on the world map; items and gear it has no row for are gone from the bag,
/// the storehouse and the party's hands, and such conditions from the characters. Nothing else is changed, and a save
/// that names nothing unknown is not touched. The mod's progress (its flags and variables) stays in the save, so it is
/// still there when the mod is put back.
/// </summary>
/// <remarks>
/// The shape of the save, FF1 PR 1.2.1.0, read out of 22 save files: JSON objects whose lists are JSON again inside a string,
/// "{"target":["{...}"]}" for a list and "{"keys":[...],"values":["{...}"]}" for the gear by slot. An empty
/// slot holds a content of its own ("Empty"), whose count is the bag's.
/// </remarks>
public static class SaveEdit
{
    private const string Target = "target", ContentId = "contentId", Count = "count", MapId = "mapId", Id = "id";
    private const string Vehicles = "ownedTransportationList";
    private const string WorldArea = "MSG_MAP_NAME_01";
    private const int FlagBits = 32, DirectionDown = 4, Nowhere = -1;
    private const int NoBattleSteps = 1_000_000, UsualSteps = 100, FirstModMap = 900;
    private const double PartyLayer = 149, NoPlace = 1000;
    private const char StackSeparator = '/', PointSeparator = '-';

    private static readonly string[] ItemLists = { "normalOwnedItemList", "importantOwendItemList", "warehouseItemList" };

    /// <summary>What an empty hand, shield arm, body, head and arm hold (content.csv 62, 130-133).</summary>
    private static readonly IReadOnlyDictionary<int, int> EmptyGear = new Dictionary<int, int>
    {
        [1] = 62, [2] = 130, [3] = 131, [4] = 132, [5] = 133,
    };

    private static readonly JsonSerializerOptions Plain = new() { Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping };

    /// <summary>The save changed so that the game can load it, or null when it can as it is.</summary>
    public static Rescued? Rescue(SaveTexts save, IGameTables game)
    {
        JsonObject user = Object(save.User), map = Object(save.Map), storage = Object(save.Storage);
        var removed = new SortedSet<int>();
        RemoveItems(user, game, removed);
        RemoveGear(user, game, removed);
        int at = Int(map, MapId);
        bool moved = !game.HasMap(at);
        if (moved)
        {
            PutOutside(user, map, storage);
        }
        bool mended = (!game.HasMap(FirstModMap) && LetMonstersCome(map)) | BringVehiclesBack(user, game) | DropOldWaysBack(map, game)
            | RemoveConditions(user, game);
        if (!moved && !mended && removed.Count == 0)
        {
            return null;
        }
        if (moved || removed.Count > 0)
        {
            map[Announcement.Note] = Announcement.NoteFor(moved, removed.Count > 0);
        }
        var texts = new SaveTexts(Changed(save.User, user), Changed(save.Map, map), Changed(save.Storage, storage));
        return new Rescued(texts, moved ? at : 0, removed);
    }

    private static void RemoveItems(JsonObject user, IGameTables game, ISet<int> removed)
    {
        foreach (string list in ItemLists)
        {
            Filter(user, list, item => Known(Int(Object(item!.GetValue<string>()), ContentId), game, removed));
        }
        Filter(user, "normalOwnedItemSortIdList", id => id is not JsonValue v || !v.TryGetValue(out int n) || Known(n, game, removed));
    }

    private static bool Known(int content, IGameTables game, ISet<int> removed)
    {
        if (game.HasContent(content))
        {
            return true;
        }
        removed.Add(content);
        return false;
    }

    private static void RemoveGear(JsonObject user, IGameTables game, ISet<int> removed)
    {
        JsonObject party = Object(Str(user, "ownedCharacterList"));
        var members = party[Target]!.AsArray();
        bool any = false;
        for (int i = 0; i < members.Count; i++)
        {
            JsonObject member = Object(members[i]!.GetValue<string>());
            JsonObject worn = Object(Str(member, "equipmentList"));
            JsonArray slots = worn["keys"]!.AsArray(), gear = worn["values"]!.AsArray();
            bool changed = false;
            for (int s = 0; s < gear.Count; s++)
            {
                if (Known(Int(Object(gear[s]!.GetValue<string>()), ContentId), game, removed))
                {
                    continue;
                }
                int empty = EmptyGear.GetValueOrDefault(slots[s]!.GetValue<int>(), EmptyGear[5]);
                gear[s] = Text(new JsonObject { [ContentId] = empty, [Count] = CountInBag(user, empty) });
                changed = true;
            }
            if (changed)
            {
                member["equipmentList"] = Text(worn);
                members[i] = Text(member);
                any = true;
            }
        }
        if (any)
        {
            user["ownedCharacterList"] = Text(party);
        }
    }

    /// <summary>A condition worn with a mod's ring is saved with the character, beside the ring.</summary>
    private static bool RemoveConditions(JsonObject user, IGameTables game) =>
        EditList(user, "ownedCharacterList", member =>
        {
            const string parameter = "parameter", conditions = "currentConditionList";
            if (Str(member, parameter) is not { Length: > 0 } text)
            {
                return false;
            }
            JsonObject now = Object(text);
            string before = Str(now, conditions);
            Filter(now, conditions, id => game.HasCondition(Int(id)));
            if (Str(now, conditions) == before)
            {
                return false;
            }
            member[parameter] = Text(now);
            return true;
        });

    /// <summary>The bag's count of a content; one that is not there is put in.</summary>
    private static int CountInBag(JsonObject user, int content)
    {
        JsonObject bag = Object(Str(user, ItemLists[0]));
        JsonArray items = bag[Target]!.AsArray();
        foreach (JsonNode? item in items)
        {
            JsonObject entry = Object(item!.GetValue<string>());
            if (Int(entry, ContentId) == content)
            {
                return Int(entry, Count);
            }
        }
        items.Add(Text(new JsonObject { [ContentId] = content, [Count] = 1 }));
        user[ItemLists[0]] = Text(bag);
        return 1;
    }

    private static void PutOutside(JsonObject user, JsonObject map, JsonObject storage)
    {
        WorldDoor door = DoorOf(Str(map, "telepoCacheData"), Str(user, "currentArea"));
        if (door.ParkedFlag != 0)
        {
            if (Flag(storage, door.ParkedFlag))
            {
                ClearFlag(storage, door.ParkedFlag);
                PartyAboardShip(user);
            }
            else
            {
                // no ship waits there, so the party cannot be put on the sea
                door = WorldDoors.Fallback;
            }
        }
        map[MapId] = WorldDoors.World;
        map["pointIn"] = -1; // the saved cell, not one of the map's entry points
        map["transportationId"] = door.Vehicle;
        map["carryingHoverShip"] = false;
        map["playerEntity"] = Text(new JsonObject { ["position"] = Place(door.X, door.Y, PartyLayer), ["direction"] = DirectionDown });
        map["companionEntity"] = "";
        map["gpsData"] = Text(new JsonObject { [MapId] = WorldDoors.World, ["areaId"] = 1, ["gpsId"] = 1, ["width"] = 256, ["height"] = 256 });
        map["telepoCacheData"] = "";
        map["timerData"] = "";
        user["currentArea"] = WorldArea;
        user["currentLocation"] = "";
    }

    /// <summary>The door the party went in by: the way back the game keeps for Exit, else the dungeon's name.</summary>
    private static WorldDoor DoorOf(string waysBack, string area) =>
        waysBack.Split(StackSeparator).Select(DoorOfPoint).FirstOrDefault(d => d != null)
        ?? WorldDoors.All.FirstOrDefault(d => d.Area == area)
        ?? WorldDoors.Fallback;

    private static WorldDoor? DoorOfPoint(string wayBack) =>
        WorldDoors.All.FirstOrDefault(d => wayBack == $"{WorldDoors.World}{PointSeparator}{d.WorldPoint}");

    /// <summary>The ship's entry as the game writes it for a party that saves at sea: on the world, no cell.</summary>
    private static void PartyAboardShip(JsonObject user) =>
        EditList(user, Vehicles, vehicle => Int(vehicle, Id) == WorldDoors.Ship && Put(vehicle, WorldDoors.World, Place(NoPlace, NoPlace, 0)));

    /// <summary>A vehicle left on a map the game has no row for: the ship waits on the sea at the mod's door there, any
    /// other is nowhere, which is how the game keeps one the party has not got.</summary>
    private static bool BringVehiclesBack(JsonObject user, IGameTables game) =>
        EditList(user, Vehicles, vehicle =>
        {
            int at = Int(vehicle, MapId);
            if (at == Nowhere || game.HasMap(at))
            {
                return false;
            }
            return WorldDoors.All.FirstOrDefault(d => d.Vehicle == WorldDoors.Ship && Int(vehicle, Id) == WorldDoors.Ship) is { } sea
                ? Put(vehicle, WorldDoors.World, Place(sea.X, sea.Y, PartyLayer))
                : Put(vehicle, Nowhere, Place(NoPlace, NoPlace, 0));
        });

    private static bool Put(JsonObject vehicle, int map, JsonObject place)
    {
        vehicle[MapId] = map;
        vehicle["position"] = place;
        return true;
    }

    /// <summary>Edits a list's entries in place; true when any was changed.</summary>
    private static bool EditList(JsonObject user, string name, Func<JsonObject, bool> edit)
    {
        JsonObject owner = Object(Str(user, name));
        JsonArray list = owner[Target]!.AsArray();
        bool any = false;
        for (int i = 0; i < list.Count; i++)
        {
            JsonObject entry = Object(list[i]!.GetValue<string>());
            if (edit(entry))
            {
                list[i] = Text(entry);
                any = true;
            }
        }
        if (any)
        {
            user[name] = Text(owner);
        }
        return any;
    }

    /// <summary>A save on one of the game's own maps can still name a mod's world door or map as a way back for Exit:
    /// the game without the mod has no such point.</summary>
    private static bool DropOldWaysBack(JsonObject map, IGameTables game)
    {
        const string name = "telepoCacheData";
        string old = Str(map, name);
        string kept = string.Join(StackSeparator, old.Split(StackSeparator).Where(w => WayBackIsKnown(w, game)));
        if (kept == old)
        {
            return false;
        }
        map[name] = kept;
        return true;
    }

    private static bool WayBackIsKnown(string wayBack, IGameTables game) =>
        DoorOfPoint(wayBack) is { } door
            ? game.HasMap(door.Entrance)
            : !int.TryParse(wayBack.Split(PointSeparator)[0], out int map) || game.HasMap(map);

    /// <summary>On a cell where Dawn of Souls has no battles the mod puts the next one a million steps away (its
    /// Battles.Unreachable) and takes that back on a later step. Without the mod nobody would.</summary>
    private static bool LetMonstersCome(JsonObject map)
    {
        const string stepsToBattle = "subtractSteps";
        if (Int(map, stepsToBattle) < NoBattleSteps)
        {
            return false;
        }
        map[stepsToBattle] = UsualSteps;
        map["moveCount"] = 0;
        return true;
    }

    private static JsonObject Place(double x, double y, double z) => new() { ["x"] = x, ["y"] = y, ["z"] = z };

    // the scenario flags are 32-bit words without a sign
    private static bool Flag(JsonObject storage, int flag) =>
        ((storage["scenario"]!.AsArray()[flag / FlagBits]!.GetValue<uint>() >> (flag % FlagBits)) & 1) != 0;

    private static void ClearFlag(JsonObject storage, int flag)
    {
        JsonArray words = storage["scenario"]!.AsArray();
        words[flag / FlagBits] = words[flag / FlagBits]!.GetValue<uint>() & ~(1u << (flag % FlagBits));
    }

    /// <summary>Keeps the entries of a "target" list that pass; a list where all do is left as it was, letter for letter.</summary>
    private static void Filter(JsonObject owner, string name, Func<JsonNode?, bool> keep)
    {
        string text = Str(owner, name);
        if (text.Length == 0)
        {
            return;
        }
        JsonObject list = Object(text);
        JsonArray items = list[Target]!.AsArray();
        var kept = items.Where(keep).ToList();
        if (kept.Count == items.Count)
        {
            return;
        }
        items.Clear();
        kept.ForEach(items.Add);
        owner[name] = Text(list);
    }

    /// <summary>The new text, or the save's own, letter for letter, when nothing in it changed.</summary>
    private static string Changed(string old, JsonObject now)
    {
        string text = Text(now);
        return text == Text(Object(old)) ? old : text;
    }

    private static JsonObject Object(string text) => JsonNode.Parse(text)!.AsObject();
    private static string Text(JsonNode node) => node.ToJsonString(Plain);
    private static string Str(JsonObject o, string name) => o[name]?.GetValue<string>() ?? "";
    private static int Int(JsonObject o, string name) => Int(o[name]);
    private static int Int(JsonNode? n) => n!.GetValue<int>();
}
