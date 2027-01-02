// The two hooks below (the door's destination rewritten in FieldController.OnCacheTelepoPoint, a
// chest's contents set in EventActionTreasure.CreateTask) follow FF1PRAP (github.com/wildham0,
// Patches/NextMapData.cs and Patches/Treasures.cs), MIT License, Copyright (c) 2025 wildham:
//
// Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
// associated documentation files (the "Software"), to deal in the Software without restriction,
// including without limitation the rights to use, copy, modify, merge, publish, distribute,
// sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is
// furnished to do so, subject to the following conditions: The above copyright notice and this
// permission notice shall be included in all copies or substantial portions of the Software.
// THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT
// NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
// NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES
// OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN
// CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using HarmonyLib;
using Last.Entity.Field;
using Last.Interpreter;
using Last.Management;
using Last.Map;
using SoulOfChaos.Core;

namespace SoulOfChaos;

/// <summary>
/// Dawn of Souls' visits: taking a dungeon entrance's stairs rolls a new order of its floors, with
/// a start point and chest positions on each (Core/Generator.cs); each later staircase leads to the
/// visit's next floor. Every floor's stairs lead to arrival point <c>stairs_point</c>, which this
/// redirects. A roll also brings the dungeon's bosses back and refills its chests (empties the
/// positions not rolled), as on Dawn of Souls. The visit (dungeon, floor, seed) is kept in the
/// save's ScenarioVariables.
/// </summary>
internal static class Visits
{
    private const string DataFile = "visits.json";
    // ScenarioVariable indices for the visit: the game keeps 16 (kGlobalVariables, FF1 PR 1.2.1.0)
    // and its scripts use 0-2; the last three are the visit's
    internal const int VarDungeon = 13, VarFloor = 14, VarSeed = 15;
    private const int NoVisit = 0; // VarDungeon holds the dungeon index + 1
    // the chest lines the builder writes (scripts/soc_floor.py MSG_CHEST_GIL, MSG_CHEST_ITEM): Dawn of Souls' wording
    private const string GilMessage = "MSG_SOC_CHEST_GIL", ItemMessage = "MSG_SOC_CHEST_ITEM";
    private const int GilContent = 1;

    private static int stairsPoint;
    private static readonly List<DungeonData> dungeons = new();
    private static readonly Dictionary<int, (string Group, string Asset)> assets = new();
    private static readonly Dictionary<int, int> dungeonOf = new(); // a map -> its dungeon's index
    private static readonly Random random = new();
    // a map's GBA encounter table, and each table's parties by tier ([party, weight] pairs)
    private static readonly Dictionary<int, string> tableOf = new();
    private static readonly Dictionary<string, List<List<int[]>>> tiers = new();
    // an event battle's mark -> [party, weight] (visits.json "draws": the counts DoS rolls)
    private static readonly Dictionary<string, List<int[]>> draws = new();
    private const string DrawMark = "soc_draw_"; // scripts/soc_encounters.py DRAW_MARK
    private static int floorsPerTier = 10;
    private static string titlePrefix = ""; // a floor map's title key is this + its map id
    internal static string FloorTitlePrefix => titlePrefix;
    // the maps where Save and tents work, named so (visits.json "safe_maps", from the same map rows)
    private static readonly HashSet<int> safeMaps = new();
    private static readonly HashSet<int> entrances = new();
    private static readonly List<(PropertyGotoMap Door, int Map, int Point, string Group, string Asset)> rewritten = new();

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, DataFile);
        if (!File.Exists(path))
        {
            Plugin.Log.LogWarning($"no {DataFile}: floors keep the fixed order");
            return;
        }
        Load(File.ReadAllText(path));
        Treasures.Load(modFolder);
        harmony.Patch(
            AccessTools.Method(typeof(FieldController), nameof(FieldController.OnCacheTelepoPoint)),
            prefix: new HarmonyMethod(typeof(Visits), nameof(DoorPrefix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(EventActionTreasure), nameof(EventActionTreasure.CreateTask)),
            prefix: new HarmonyMethod(typeof(Visits), nameof(TreasurePrefix))
        );
        // a floor's title is its depth in the current visit, whenever it is read (after a load too)
        harmony.Patch(
            AccessTools.Method(typeof(MessageManager), nameof(MessageManager.GetMessage)),
            prefix: new HarmonyMethod(typeof(Visits), nameof(TitlePrefix))
        );
        // the floor's encounter table hands out a battle's party (the harness forces parties here too)
        harmony.Patch(
            AccessTools.Method(typeof(EncountTable), nameof(EncountTable.GetEncountData)),
            postfix: new HarmonyMethod(typeof(Visits), nameof(EncounterPostfix)) { priority = Priority.High }
        );
        // a script's map change (a task floor's stairs): the destination the game loads is the one
        // given to LoadData.NextMapData, not the script's operands (rewriting those did nothing:
        // seen 2026-11-28, FF1 PR 1.2.1.0)
        harmony.Patch(
            AccessTools.Method(typeof(LoadData), nameof(LoadData.NextMapData), new[] { typeof(int), typeof(int), typeof(ViewType) }),
            prefix: new HarmonyMethod(typeof(Visits), nameof(NextMapPrefix))
        );
        // the script command's handler (External.Misc in FF1 PR 1.2.1.0's interop)
        var encount = AccessTools.Method(typeof(Last.Interpreter.Instructions.External.Misc), "Encount");
        if (encount != null)
        {
            harmony.Patch(encount, prefix: new HarmonyMethod(typeof(Visits), nameof(ScriptEncountPrefix)));
        }
        else
        {
            Plugin.Log.LogWarning("visits: no Encount command handler; floor battles keep their built party");
        }
        Plugin.Log.LogInfo($"visits: {dungeons.Count} dungeons roll their floors on each entry");
    }

    private static void Load(string json)
    {
        using JsonDocument doc = JsonDocument.Parse(json);
        JsonElement root = doc.RootElement;
        stairsPoint = root.GetProperty("stairs_point").GetInt32();
        if (root.TryGetProperty("title_prefix", out JsonElement prefix))
        {
            titlePrefix = prefix.GetString() ?? "";
        }
        if (root.TryGetProperty("safe_maps", out JsonElement safe))
        {
            safeMaps.UnionWith(Ints(safe));
        }
        if (root.TryGetProperty("floors_per_tier", out JsonElement perTier))
        {
            floorsPerTier = perTier.GetInt32();
        }
        if (root.TryGetProperty("route_rolls", out JsonElement routes))
        {
            foreach (JsonElement r in routes.EnumerateArray())
            {
                routeSwaps[r.GetProperty("map").GetInt32()] = r.GetProperty("swaps").EnumerateArray()
                    .Select(w => new Swap(w.GetProperty("flag").GetInt32(), w.GetProperty("from").GetInt32(), w.GetProperty("to").GetInt32()))
                    .ToList();
            }
        }
        if (root.TryGetProperty("stage_rolls", out JsonElement rolls))
        {
            foreach (JsonElement r in rolls.EnumerateArray())
            {
                stageRolls[r.GetProperty("map").GetInt32()] = r.GetProperty("flags").EnumerateArray().Select(e => e.GetInt32()).ToArray();
            }
        }
        if (root.TryGetProperty("draws", out JsonElement drawList))
        {
            foreach (JsonProperty t in drawList.EnumerateObject())
            {
                draws[t.Name] = t.Value.EnumerateArray().Select(pw => Ints(pw).ToArray()).ToList();
            }
        }
        if (root.TryGetProperty("encounters", out JsonElement encounters))
        {
            foreach (JsonProperty t in encounters.EnumerateObject())
            {
                tiers[t.Name] = t.Value.EnumerateArray()
                    .Select(tier => tier.EnumerateArray().Select(pw => Ints(pw).ToArray()).ToList())
                    .ToList();
            }
        }
        foreach (JsonElement d in root.GetProperty("dungeons").EnumerateArray())
        {
            entrances.Add(d.GetProperty("entrance").GetInt32());
            var entryLists = new[] { "pool", "alternate_entries" }
                .Where(k => d.TryGetProperty(k, out _))
                .ToDictionary(k => k, k => d.GetProperty(k).EnumerateArray().ToList());
            foreach (JsonElement p in entryLists.Values.SelectMany(x => x))
            {
                if (p.TryGetProperty("table", out JsonElement t) && t.ValueKind == JsonValueKind.String)
                {
                    tableOf[p.GetProperty("map").GetInt32()] = t.GetString()!;
                }
            }
            List<PoolEntry> Entries(string key) => !entryLists.TryGetValue(key, out var list)
                ? new List<PoolEntry>()
                : list.Select(p => new PoolEntry(
                    p.GetProperty("map").GetInt32(),
                    Ints(p.GetProperty("starts")),
                    p.GetProperty("slots").GetInt32(),
                    Ints(p.GetProperty("chest_flags")),
                    Ints(p.GetProperty("chest_counts")),
                    p.TryGetProperty("chest_floors", out JsonElement floors)
                        ? floors.EnumerateArray().Select(f => (IReadOnlyList<int>)Ints(f).ToList()).ToList()
                        : null
                )).ToList();
            var pool = Entries("pool");
            var contents = d.GetProperty("contents").EnumerateArray().Select(row =>
                (IReadOnlyList<int[]?>)row.EnumerateArray()
                    .Select(c => c.ValueKind == JsonValueKind.Null ? null : Ints(c).ToArray())
                    .ToList()
            ).ToList();
            var bosses = d.GetProperty("boss_floors").EnumerateObject()
                .ToDictionary(b => int.Parse(b.Name), b => b.Value.GetInt32());
            dungeons.Add(new DungeonData(
                d.GetProperty("index").GetInt32(),
                d.GetProperty("name").GetString() ?? "",
                d.GetProperty("entrance").GetInt32(),
                d.GetProperty("floors").GetInt32(),
                bosses,
                pool,
                contents,
                Ints(d.GetProperty("boss_flags")),
                d.TryGetProperty("alternate_map", out JsonElement alt) ? alt.GetInt32() : -1,
                d.TryGetProperty("alternates", out JsonElement alts) ? Ints(alts) : null,
                Entries("alternate_entries"),
                d.TryGetProperty("event_chests", out JsonElement eventChests)
                    ? eventChests.EnumerateArray().Select(c => new EventChest(
                        c.GetProperty("map").GetInt32(),
                        c.GetProperty("chest_flag").GetInt32(),
                        c.GetProperty("stage").GetInt32(),
                        Ints(c.GetProperty("floor")).ToList())).ToList()
                    : null,
                d.TryGetProperty("boss_chest_flags", out JsonElement bossChests) ? Ints(bossChests) : null,
                d.TryGetProperty("visited_flag", out JsonElement visited) ? visited.GetInt32() : 0,
                d.TryGetProperty("order_swaps", out JsonElement swaps)
                    ? swaps.EnumerateObject().ToDictionary(s => int.Parse(s.Name), s => (s.Value[0].GetInt32(), s.Value[1].GetInt32()))
                    : null
            ));
            foreach (JsonProperty m in d.GetProperty("maps").EnumerateObject())
            {
                dungeonOf[int.Parse(m.Name)] = d.GetProperty("index").GetInt32();
                assets[int.Parse(m.Name)] = (
                    m.Value.GetProperty("group").GetString() ?? "",
                    m.Value.GetProperty("asset").GetString() ?? ""
                );
            }
        }
    }

    private static List<int> Ints(JsonElement array) => array.EnumerateArray().Select(e => e.GetInt32()).ToList();

    internal static VisitState? Current() => CurrentIn(DataStorage.Instance);

    internal static VisitState? CurrentIn(DataStorage? s)
    {
        if (s == null)
        {
            return null;
        }
        int dungeon = s.Get(DataStorage.Category.kScenarioVariable, VarDungeon);
        if (dungeon == NoVisit)
        {
            return null;
        }
        return new VisitState(
            dungeon - 1,
            s.Get(DataStorage.Category.kScenarioVariable, VarFloor),
            unchecked((uint)s.Get(DataStorage.Category.kScenarioVariable, VarSeed))
        );
    }

    private static void Store(VisitState v)
    {
        DataStorage s = DataStorage.Instance;
        ModStorage.Set(s, DataStorage.Category.kScenarioVariable, VarDungeon, v.Dungeon + 1);
        ModStorage.Set(s, DataStorage.Category.kScenarioVariable, VarFloor, v.Floor);
        ModStorage.Set(s, DataStorage.Category.kScenarioVariable, VarSeed, unchecked((int)v.Seed));
    }

    internal static IReadOnlyList<DungeonData> All => dungeons;

    internal static DungeonData? Dungeon(int index) => dungeons.FirstOrDefault(d => d.Index == index);

    /// <summary>The dungeon a map belongs to (its entrance, floors and side maps), or -1.</summary>
    internal static int DungeonOf(int map) => dungeonOf.TryGetValue(map, out int d) ? d : -1;

    /// <summary>A staircase: roll a visit on an entrance, step to the visit's next floor elsewhere.</summary>
    // Dawn of Souls' 0xA0 (Lifespring 0x96 Seahold): the floor's task stage rand % 3 on a fresh
    // entry. Rolled as the stairs are taken, into two flags the map script copies into the stage
    // (it clears the floor's own flags on arrival): 1 sets the first, 2 both.
    private static readonly Dictionary<int, int[]> stageRolls = new();

    // Lifespring 0x99's route (Dawn of Souls' 0xAD, rand & 3 on arrival from the stairs): two bits,
    // each sending a warp door bound for one area to the other (visits.json "route_rolls")
    private sealed record Swap(int Flag, int From, int To);

    private static readonly Dictionary<int, List<Swap>> routeSwaps = new();

    internal static void RollRoute(int map)
    {
        if (!routeSwaps.TryGetValue(map, out var swaps))
        {
            return;
        }
        foreach (Swap w in swaps)
        {
            ModStorage.Set(DataStorage.Instance, DataStorage.Category.kScenarioFlag1, w.Flag, random.Next(2));
        }
        Plugin.Log.LogInfo($"visits: map {map}: route " + string.Join(", ", swaps.Select(w => DataStorage.Instance.Get(DataStorage.Category.kScenarioFlag1, w.Flag))));
    }

    /// <summary>A warp door on the route's map bound for a point the route sends elsewhere.</summary>
    private static bool SwapRoute(PropertyGotoMap door)
    {
        if (!routeSwaps.TryGetValue(door.MapId, out var swaps) || (UserDataManager.Instance()?.CurrentMapId ?? -1) != door.MapId)
        {
            return false;
        }
        foreach (Swap w in swaps)
        {
            if (door.PointId == w.From && DataStorage.Instance.Get(DataStorage.Category.kScenarioFlag1, w.Flag) != 0)
            {
                rewritten.Add((door, door.MapId, door.PointId, door.AssetGroupName, door.AssetName));
                door.PointId = w.To;
                return true;
            }
        }
        return false;
    }

    /// <summary>The task stage a map was last rolled (0, 1 or 2; 0 on a map without one).</summary>
    internal static int Stage(int map) =>
        stageRolls.TryGetValue(map, out int[]? flags)
            ? flags.Count(f => DataStorage.Instance.Get(DataStorage.Category.kScenarioFlag1, f) != 0)
            : 0;

    private static void RollStage(int map)
    {
        RollRoute(map);
        if (!stageRolls.TryGetValue(map, out int[]? flags) || flags.Length < 2)
        {
            return;
        }
        int stage = random.Next(3);
        ModStorage.Set(DataStorage.Instance, DataStorage.Category.kScenarioFlag1, flags[0], stage >= 1 ? 1 : 0);
        ModStorage.Set(DataStorage.Instance, DataStorage.Category.kScenarioFlag1, flags[1], stage == 2 ? 1 : 0);
        Plugin.Log.LogInfo($"visits: map {map}: task stage {stage} this visit");
    }

    private static void DoorPrefix(PropertyGotoMap propertyGotoMap)
    {
        try
        {
            // the game keeps a map's door properties: put back the doors this rewrote before (their
            // map change is long done), or the same stairs would skip the next roll
            foreach (var (door, map, point, group, name) in rewritten)
            {
                door.MapId = map;
                door.PointId = point;
                door.AssetGroupName = group;
                door.AssetName = name;
            }
            rewritten.Clear();
            if (propertyGotoMap != null && DataStorage.Instance != null && SwapRoute(propertyGotoMap))
            {
                return;
            }
            if (propertyGotoMap == null || propertyGotoMap.PointId != stairsPoint || DataStorage.Instance == null)
            {
                return;
            }
            var next = NextFloor(propertyGotoMap.MapId);
            if (next == null)
            {
                return;
            }
            var (nextMap, nextPoint, floor) = next.Value;
            rewritten.Add((
                propertyGotoMap,
                propertyGotoMap.MapId,
                propertyGotoMap.PointId,
                propertyGotoMap.AssetGroupName,
                propertyGotoMap.AssetName
            ));
            propertyGotoMap.MapId = nextMap;
            propertyGotoMap.PointId = nextPoint;
            if (assets.TryGetValue(nextMap, out var asset))
            {
                propertyGotoMap.AssetGroupName = asset.Group;
                propertyGotoMap.AssetName = asset.Asset;
            }
            var roll = (Map: nextMap, Floor: floor);
            // the floor's banner shows the depth, as Dawn of Souls' does, whichever map it is
            var text = MessageManager.Instance?.GetMessageDictionary();
            if (text != null && titlePrefix.Length > 0)
            {
                text[$"{titlePrefix}{roll.Map}"] = FloorName(text, VisitLogic.FloorNameKey(roll.Floor, safeMaps.Contains(roll.Map)));
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"visits: stairs: {e}");
        }
    }

    /// <summary>The stairs taken (bound for the fixed order's <paramref name="fixedMap"/>): on a visit,
    /// the visit's next floor (map, arrival point, floor index), with the visit stored and the
    /// floor's rolls made; null to keep the fixed stairs (no visit).</summary>
    private static (int Map, int Point, int Floor)? NextFloor(int fixedMap)
    {
        int here = UserDataManager.Instance()?.CurrentMapId ?? -1;
        DungeonData? entrance = dungeons.FirstOrDefault(d => d.Entrance == here);
        VisitState? visit;
        if (entrance != null)
        {
            visit = Roll(entrance);
        }
        else
        {
            visit = Current();
            if (visit == null)
            {
                RollStage(fixedMap);
                return null; // no visit (a save from the fixed order): the fixed stairs stand
            }
            visit = visit with { Floor = visit.Floor + 1 };
        }
        DungeonData d = Dungeon(visit.Dungeon)!;
        List<FloorRoll> floors = VisitLogic.Floors(d, visit.Seed);
        int floor = VisitLogic.Built(floors, visit.Floor);
        if (floor < 0)
        {
            return null;
        }
        visit = visit with { Floor = floor };
        Store(visit);
        FloorRoll roll = floors[floor];
        RollStage(roll.Map);
        var text = MessageManager.Instance?.GetMessageDictionary();
        if (text != null && titlePrefix.Length > 0)
        {
            text[$"{titlePrefix}{roll.Map}"] = FloorName(text, VisitLogic.FloorNameKey(floor, safeMaps.Contains(roll.Map)));
        }
        Plugin.Log.LogInfo($"visits: {d.Name} B{floor + 1} is map {roll.Map} (start {roll.Start}, chests {roll.ChestMask:x})");
        return (roll.Map, VisitLogic.Arrival(d, roll, stairsPoint), floor);
    }

    /// <summary>A map change by number to the stairs point (a task floor's stairs, which its event
    /// runs once the task is done): the same visit step as a door's. A door's own change arrives
    /// here already rewritten to an arrival point, so it is not stepped twice.</summary>
    private static void NextMapPrefix(ref int mapId, ref int point)
    {
        try
        {
            if (point != stairsPoint || DataStorage.Instance == null)
            {
                return;
            }
            var next = NextFloor(mapId);
            if (next != null)
            {
                mapId = next.Value.Map;
                point = next.Value.Point;
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"visits: script stairs: {e}");
        }
    }

    /// <summary>A new visit: new floors, bosses back, chests refilled (empty where not rolled).</summary>
    private static VisitState Roll(DungeonData d)
    {
        uint seed = OrderMend.NewVisit(d, unchecked((uint)random.Next() ^ ((uint)random.Next() << 1)));
        var visit = new VisitState(d.Index, 0, seed);
        DataStorage s = DataStorage.Instance;
        Migration.MarkNewLayout(s);
        Treasures.Remember(s); // the visit this one replaces: its floors and flags are about to go
        foreach (int flag in d.BossFlags)
        {
            ModStorage.Set(s, DataStorage.Category.kScenarioFlag1, flag, 0);
        }
        foreach (var (flag, value) in VisitLogic.ChestFlags(d, VisitLogic.Floors(d, seed)))
        {
            ModStorage.Set(s, DataStorage.Category.kTreasureFlag1, flag, value);
        }
        Plugin.Log.LogInfo($"visits: {d.Name}: a new visit (seed {seed:x8})");
        return visit;
    }

    internal static string? NameKey(DungeonData d, VisitState visit, int map) =>
        VisitLogic.NameKey(d, visit, map, entrances, safeMaps);

    /// <summary>A floor's name in the language played ("B1", "1. UG"..., marked on a safe map), as the builder
    /// wrote it for every depth (scripts/soc_dungeon.py floor_key, soc_languages_words.py).</summary>
    private static string FloorName(Il2CppSystem.Collections.Generic.Dictionary<string, string> text, string key) =>
        text.ContainsKey(key) ? text[key] : key;

    private static void TitlePrefix(MessageManager __instance, string key)
    {
        try
        {
            if (titlePrefix.Length == 0 || key == null || !key.StartsWith(titlePrefix, StringComparison.Ordinal))
            {
                return;
            }
            var text = __instance.GetMessageDictionary();
            if (SaveList.NameOf(key) is string saved)
            {
                text[key] = FloorName(text, saved);
                return;
            }
            if (!int.TryParse(key.Substring(titlePrefix.Length), out int map))
            {
                return;
            }
            VisitState? visit = Current();
            DungeonData? d = visit == null ? null : Dungeon(visit.Dungeon);
            if (d == null)
            {
                return;
            }
            if (NameKey(d, visit!, map) is string name)
            {
                text[key] = FloorName(text, name);
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"visits: title: {e}");
        }
    }

    /// <summary>A party of the map's table at the visit's depth (Dawn of Souls' tier = floor / 10),
    /// by the table's weights; off a visit (with <paramref name="offVisit"/>) at the shallowest
    /// tier. 0 when the map has no table here.</summary>
    internal static int DrawParty(int map, bool offVisit)
    {
        string? table = Battles.TakeTableFor(map);
        bool cellTable = table != null; // a table the cell names (the small worlds' sea): one tier
        if ((table == null && !tableOf.TryGetValue(map, out table)) || !tiers.TryGetValue(table, out var byTier) || byTier.Count == 0)
        {
            return 0;
        }
        VisitState? visit = Current();
        DungeonData? d = visit == null ? null : Dungeon(visit.Dungeon);
        int tier;
        if (d != null && d.Entries.Any(p => p.Map == map))
        {
            tier = VisitLogic.Tier(visit!.Floor, floorsPerTier, byTier.Count);
        }
        else if (offVisit || cellTable)
        {
            tier = 0;
        }
        else
        {
            return 0;
        }
        var weighted = byTier[tier];
        int total = VisitLogic.TotalWeight(weighted);
        return total > 0 ? VisitLogic.Pick(weighted, random.Next(total)) : 0;
    }

    /// <summary>A battle on a visit's floor: drawn by <see cref="DrawParty"/>.</summary>
    private static void EncounterPostfix(ref Last.Data.Master.MonsterParty __result)
    {
        try
        {
            if (__result == null)
            {
                return; // no battle this step (the game asks on every step): keep it that way
            }
            int here = UserDataManager.Instance()?.CurrentMapId ?? -1;
            int party = DrawParty(here, offVisit: false);
            var row = party > 0
                ? Last.Data.Master.MasterManager.Instance?.GetData<Last.Data.Master.MonsterParty>(party)
                : null;
            if (row != null)
            {
                __result = row;
                Plugin.Log.LogInfo($"visits: battle on map {here}: party {party}");
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"visits: encounter: {e}");
        }
    }

    private const string FloorBattleMark = "soc_floor_battle"; // scripts/soc_trial.py FLOOR_BATTLE_MARK

    /// <summary>A script's Encount marked as "a battle of the floor's" (Earthgift 0x8A's soldiers,
    /// Dawn of Souls' 0x94): its party drawn as the floor's random battles are.</summary>
    private static void ScriptEncountPrefix(Last.Interpreter.MainCore mc)
    {
        try
        {
            var ops = mc?.currentInstruction?.operands;
            if (ops?.sValues == null || ops.iValues == null || ops.sValues.Length < 2)
            {
                return;
            }
            string mark = ops.sValues[1] ?? "";
            if (mark.StartsWith(DrawMark, StringComparison.Ordinal) && draws.TryGetValue(mark, out List<int[]>? list))
            {
                // an event battle whose counts Dawn of Souls rolls (Undead Castle's Revenants: 1-5)
                int total = VisitLogic.TotalWeight(list);
                if (total > 0)
                {
                    ops.iValues[0] = VisitLogic.Pick(list, random.Next(total));
                    Plugin.Log.LogInfo($"visits: {mark}: party {ops.iValues[0]}");
                }
                return;
            }
            if (mark != FloorBattleMark)
            {
                return;
            }
            int here = UserDataManager.Instance()?.CurrentMapId ?? -1;
            int party = DrawParty(here, offVisit: true);
            if (party > 0)
            {
                ops.iValues[0] = party;
                Plugin.Log.LogInfo($"visits: a floor battle on map {here}: party {party}");
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"visits: floor battle: {e}");
        }
    }

    /// <summary>A chest on a rolled position holds its floor's entry for that position.</summary>
    private static void TreasurePrefix(FieldTresureBox tresureBoxEntity)
    {
        try
        {
            PropertyTresureBox? prop = tresureBoxEntity?.tresureBoxProperty;
            VisitState? visit = Current();
            if (prop == null || visit == null)
            {
                return;
            }
            DungeonData? d = Dungeon(visit.Dungeon);
            int[]? content = d == null ? null : VisitLogic.Content(d, VisitLogic.Floors(d, visit.Seed), prop.FlagId);
            if (content == null)
            {
                return;
            }
            prop.ContentId = content[0];
            prop.ContentNum = content[1];
            prop.MessageKey = content[0] == GilContent ? GilMessage : ItemMessage;
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"visits: chest: {e}");
        }
    }
}
