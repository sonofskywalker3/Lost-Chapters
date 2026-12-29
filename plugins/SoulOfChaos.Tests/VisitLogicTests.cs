using System.Collections.Generic;
using System.Linq;
using SoulOfChaos.Core;
using Xunit;

namespace SoulOfChaos.Tests;

public class VisitLogicTests
{
    private const int Stairs = 63;

    // three normal maps (one not built) and a boss floor 4; two chest positions on map 100
    private static DungeonData Dungeon() => new(
        0,
        "Earthgift Shrine",
        900,
        4,
        new Dictionary<int, int> { [4] = 915 },
        new List<PoolEntry>
        {
            new(100, new[] { 1, 2 }, 2, new[] { 301, 302 }, new[] { 1, 1, 1, 1 }, new[] { new[] { 40, 552 }, new[] { 41 } }),
            new(101, new[] { 1 }, 1, new[] { 303 }, new[] { 1 }, new[] { new int[0] }), // a town floor's spot
            new(0, new[] { 0 }, 0, new int[0], new int[0]),
        },
        new List<IReadOnlyList<int[]?>>
        {
            new[] { new[] { 2, 1 }, new[] { 9, 1 } },
            new[] { new[] { 3, 1 }, new[] { 10, 1 } },
            new[] { new[] { 4, 1 }, new[] { 11, 1 } },
            new int[]?[0],
        },
        new[] { 901 }
    );

    [Fact]
    public void AVisitIsAPureFunctionOfItsSeed()
    {
        var d = Dungeon();
        Assert.Equal(VisitLogic.Floors(d, 77).Select(f => f.Map), VisitLogic.Floors(d, 77).Select(f => f.Map));
        Assert.Equal(915, VisitLogic.Floors(d, 77)[3].Map);
    }

    [Fact]
    public void AnUnbuiltAlternateStillTakesItsDrawSoLaterFloorsMatchTheGame()
    {
        var d = Dungeon() with { AlternateMap = 0, Alternates = new[] { 0, 0, 0 } };
        var plan = VisitLogic.PlanOf(d);
        Assert.Equal(0, plan.AlternateMap);
        Assert.Equal(3, plan.Alternates.Count);
        // the order is drawn first, so the maps agree; the draws after the alternate shift by one
        var with = VisitLogic.Floors(d, 5);
        var without = VisitLogic.Floors(Dungeon(), 5);
        Assert.Equal(with.Select(f => f.Map), without.Select(f => f.Map));
    }

    [Fact]
    public void AnAlternateMapHasItsOwnStartsAndChestsWithoutJoiningTheShuffle()
    {
        // map 101 is replaced by 101 or 102 (Hellfire's 0x95, 0xD2, 0xD3); 102 has its own entry
        var alt = new PoolEntry(102, new[] { 4 }, 1, new[] { 350 }, new[] { 1, 1, 1, 1 });
        var d = Dungeon() with { AlternateMap = 101, Alternates = new[] { 101, 102 }, AlternateEntries = new[] { alt } };
        Assert.Equal(3, VisitLogic.PlanOf(d).Pool.Count);
        uint seed = Enumerable.Range(1, 500).Select(s => (uint)s).First(s => VisitLogic.Floors(d, s).Any(f => f.Map == 102));
        var floors = VisitLogic.Floors(d, seed);
        FloorRoll roll = floors.First(f => f.Map == 102);
        Assert.Equal(4, VisitLogic.Arrival(d, roll, Stairs));
        Assert.Equal(roll.ChestMask != 0 ? VisitLogic.Closed : VisitLogic.Opened, VisitLogic.ChestFlags(d, floors)[350]);
    }

    // the dungeon above with the boss's chest 300 and the battle chest 756, and each chest's second flag
    private static DungeonData Treasury() => Dungeon() with
    {
        BossChests = new[] { 300 },
        EventChests = new[] { new EventChest(100, 756, 1, new[] { 7 }) },
        VisitedFlag = 664,
    };

    private static readonly Dictionary<int, int> OpenedOnce =
        new() { [756] = 551, [300] = 552, [301] = 553, [302] = 554, [303] = 555 };

    // a visit that lays out 301 and not 302
    private static VisitState Visit(DungeonData d) => new(d.Index, 1, Enumerable.Range(1, 500).Select(s => (uint)s)
        .First(s => VisitLogic.Floors(d, s).Any(f => f.Map == 100 && f.ChestMask == 0b01)));

    [Fact]
    public void APlacesTotalIsEveryChestOfAllItsLayoutsWhereverThePartyIs()
    {
        var d = Treasury();
        var none = new TreasureCount(0, 5);
        Assert.Equal(none, PlaceLogic.Treasures(d, Visit(d), OpenedOnce, _ => false));
        Assert.Equal(none, PlaceLogic.Treasures(d, Visit(d) with { Dungeon = 3 }, OpenedOnce, _ => false));
        Assert.Equal(none, PlaceLogic.Treasures(d, null, OpenedOnce, _ => false));
    }

    [Fact]
    public void AChestTheVisitDidNotLayOutIsNotFoundThoughItsFlagIsSet()
    {
        var d = Treasury();
        var set = new HashSet<int> { 300, 301, 302, 756 };
        Assert.Equal(new[] { 300, 301, 756 }, PlaceLogic.OpenNow(d, Visit(d), set.Contains).OrderBy(f => f));
        // on another dungeon's visit, or none, only the chests no roll touches can be read from their flags
        Assert.Equal(new[] { 300, 756 }, PlaceLogic.OpenNow(d, null, set.Contains).OrderBy(f => f));
        Assert.Equal(new TreasureCount(2, 5), PlaceLogic.Treasures(d, Visit(d) with { Dungeon = 3 }, OpenedOnce, set.Contains));
    }

    [Fact]
    public void WhatWasOpenedStaysFoundWhenANewVisitFillsTheChests()
    {
        var d = Treasury();
        var set = new HashSet<int> { 301, 302 };
        set.UnionWith(PlaceLogic.ToRemember(new[] { d }, Visit(d), OpenedOnce, set.Contains));
        Assert.Contains(553, set);
        Assert.DoesNotContain(554, set);
        Assert.Empty(PlaceLogic.ToRemember(new[] { d }, Visit(d), OpenedOnce, set.Contains)); // once is enough
        foreach (var (flag, value) in VisitLogic.ChestFlags(d, VisitLogic.Floors(d, 9)))
        {
            _ = value == VisitLogic.Opened ? set.Add(flag) : set.Remove(flag);
        }
        Assert.Equal(new TreasureCount(1, 5), PlaceLogic.Treasures(d, new VisitState(d.Index, 0, 9), OpenedOnce, set.Contains));
    }

    [Fact]
    public void ASaveFromBeforeTheEntranceFlagsShowsWhichDungeonsItWasIn()
    {
        var here = Treasury();
        var rolled = new DungeonData(1, "b", 0, 0, new Dictionary<int, int>(), new[] { new PoolEntry(200, new[] { 1 }, 1, new[] { 320 }, new[] { 1 }) },
            new List<IReadOnlyList<int[]?>>(), new int[0]);
        var never = rolled with { Index = 2, Pool = new[] { new PoolEntry(300, new[] { 1 }, 1, new[] { 330 }, new[] { 1 }) } };
        var all = new[] { here, rolled, never };
        Assert.Equal(new[] { 0, 1 }, PlaceLogic.BeenIn(all, new VisitState(0, 0, 5), f => f == 320).Select(d => d.Index));
        // no stairs ever taken: the flags are another mod's
        Assert.Empty(PlaceLogic.BeenIn(all, null, f => f == 320));
    }

    [Theory]
    [InlineData(new[] { 20001 }, true)]
    [InlineData(new[] { 23999, 20000 }, true)]
    [InlineData(new[] { 128 }, false)]
    [InlineData(new[] { 24000 }, false)]
    [InlineData(new[] { 20001, 128 }, false)] // an entry it shares with the game is the game's
    [InlineData(new int[0], false)]
    public void ABestiaryEntryIsTheModsWhenAllItsRowsAre(int[] rows, bool own) => Assert.Equal(own, OwnRows.IsOwnEntry(rows));

    [Fact]
    public void FallenCopiesCountForTheirBaseMonster()
    {
        var copies = new Dictionary<int, int> { [20068] = 69, [20084] = 85 };
        Assert.Equal(new Dictionary<int, int> { [85] = 2, [69] = 1 }, OwnRows.CopiesByBase(new[] { 20084, 20147, 20068, 20084, 1 }, copies));
    }

    [Fact]
    public void OnlyPlacesBeenToGoOnTheMapAndOnlyOnce()
    {
        var rows = new Dictionary<int, int> { [2] = 20002, [0] = 20000, [1] = 20001 };
        var add = PlaceLogic.ToAdd(rows, new HashSet<int> { 33, 20001 }, _ => true);
        Assert.Equal(new[] { 20000, 20002 }, add.Select(a => a.Value));
        Assert.Equal(new[] { 2 }, PlaceLogic.ToAdd(rows, new HashSet<int>(), id => id == 20002).Select(a => a.Key));
    }

    [Fact]
    public void ADepthShopSellsShop40To43ByTensOfFloors()
    {
        var groups = new[] { 140, 141, 142, 143 };
        Assert.Equal(new[] { 140, 140, 141, 142, 143, 143 },
            new[] { 0, 9, 10, 29, 39, 45 }.Select(f => VisitLogic.DepthGroup(groups, 10, f)));
    }

    [Fact]
    public void AFloorThatRolledAnUnbuiltMapIsSkipped()
    {
        var floors = new List<FloorRoll> { new(100, 0, 0), new(0, 0, 0), new(101, 0, 0) };
        Assert.Equal(2, VisitLogic.Built(floors, 1));
        Assert.Equal(-1, VisitLogic.Built(floors, 3));
    }

    [Fact]
    public void ArrivalIsTheRolledStartOrTheStairsPointOnABossFloor()
    {
        var d = Dungeon();
        Assert.Equal(2, VisitLogic.Arrival(d, new FloorRoll(100, 1, 0), Stairs));
        Assert.Equal(Stairs, VisitLogic.Arrival(d, new FloorRoll(915, 0, 0), Stairs));
    }

    [Fact]
    public void BattlesComeFromTheTierOfTheVisitsDepthByWeight()
    {
        Assert.Equal(0, VisitLogic.Tier(9, 10, 4)); // B10
        Assert.Equal(1, VisitLogic.Tier(10, 10, 4)); // B11
        Assert.Equal(3, VisitLogic.Tier(39, 10, 4));
        var weighted = new List<int[]> { new[] { 500, 3 }, new[] { 501, 1 } };
        Assert.Equal(4, VisitLogic.TotalWeight(weighted));
        Assert.Equal(new[] { 500, 500, 500, 501 }, Enumerable.Range(0, 4).Select(r => VisitLogic.Pick(weighted, r)));
    }

    [Fact]
    public void RolledPositionsAreFullTheOthersEmptyAndHoldTheirFloorsEntry()
    {
        var d = Dungeon();
        // map 100 lands on floor 2 (index 1) with position 1 rolled
        var floors = new List<FloorRoll> { new(101, 0, 0), new(100, 0, 0b10), new(0, 0, 0), new(915, 0, 0) };
        var flags = VisitLogic.ChestFlags(d, floors);
        Assert.Equal(VisitLogic.Opened, flags[301]);
        Assert.Equal(VisitLogic.Closed, flags[302]);
        // a chest that runs an event is shut again by every new visit, whatever was rolled
        var held = d with { EventChests = new[] { new EventChest(100, 756, 1, new[] { 7 }) } };
        Assert.Equal(VisitLogic.Closed, VisitLogic.ChestFlags(held, floors)[756]);
        // and stands in its own task stage only, on its own map
        Assert.Empty(VisitLogic.AbsentEventChests(held, 100, 1));
        Assert.Equal(new[] { 7 }, VisitLogic.AbsentEventChests(held, 100, 2)[756]);
        Assert.Empty(VisitLogic.AbsentEventChests(held, 101, 0));
        Assert.Equal(new[] { 10, 1 }, VisitLogic.Content(d, floors, 302)); // floor 2's entry 1
        Assert.Null(VisitLogic.Content(d, floors, 999));
        // the position not rolled shows the floor under its chest; the rolled one is left alone
        var empty = VisitLogic.EmptySlots(d, floors, 100);
        Assert.Equal(new[] { 301 }, empty.Keys);
        Assert.Equal(new[] { 40, 552 }, empty[301]);
        // a town floor's undrawn spot not rolled: its entity goes, with no tiles to redraw
        Assert.Empty(VisitLogic.EmptySlots(d, floors, 101)[303]);
    }

    [Fact]
    public void AVehiclesSavedCellIsTheCellTheHarnessShowsInLocalUnits()
    {
        // 929 is 115 x 90; the harness: cell = (round(x/16 + w/2 - 0.5), round(h/2 - 0.5 - y/16))
        var (x, y) = VehicleLogic.CellToLocal(28, 41, 115, 90);
        Assert.Equal((-464f, 56f), (x, y));
        Assert.Equal(((int)System.Math.Round(x / 16 + 115 / 2f - 0.5f), (int)System.Math.Round(90 / 2f - 0.5f - y / 16)), (28, 41));
        Assert.Equal((28, 41), VehicleLogic.LocalToCell(x, y, 115, 90));
    }

    [Fact]
    public void ALegacyStaysPackedVehiclesUnpackExactly()
    {
        var ship = new VehicleEntry(1, 255, 0, VehicleLogic.UpperLayerZ, 2, true);
        var airship = new VehicleEntry(1023, 7, 200, 0, 255, false);
        var packed = VehicleLogic.Pack(ship, airship);
        Assert.NotNull(packed);
        Assert.True(VehicleLogic.IsKept(packed!.Value.Ship));
        Assert.Equal((ship, airship), VehicleLogic.Unpack(packed.Value.Ship, packed.Value.Airship, packed.Value.Extra));
        Assert.False(VehicleLogic.IsKept(0));
        // what does not fit is refused, never kept wrong
        Assert.Null(VehicleLogic.Pack(ship with { X = 256 }, airship));
        Assert.Null(VehicleLogic.Pack(ship, airship with { LayerZ = 150 }));
        // a vehicle the save holds nowhere (map -1 at the game's 1000,1000), as a ship owned but never moved
        var nowhere = new VehicleEntry(-1, 1000, 1000, 0, 4, true);
        var kept = VehicleLogic.Pack(nowhere, nowhere with { Owned = false });
        Assert.NotNull(kept);
        Assert.Equal((nowhere, nowhere with { Owned = false }), VehicleLogic.Unpack(kept!.Value.Ship, kept.Value.Airship, kept.Value.Extra));
    }

    // FF1 PR's vehicle state as Vehicles.cs sees it: the save's owned list and release flags (the base state),
    // the mod's variables, and what the map set-up made of them (SetData: shown when the clone's entry is on
    // this map and Enable answers owned). Each step runs the same calls the plugin's hooks make.
    private sealed class StayGame : IStayVars
    {
        public const int Canoe = 2, CanoeFlag = 516, ShipFlag = 517, AirshipFlag = 518, FootFlag = 519, SceneMap = 899;
        public static readonly SmallWorldStay Stay = new(new[]
        {
            new SmallWorld(929, 28, 41, null, null, -1),
            new SmallWorld(990, 50, 60, 70, 80, 621),
            new SmallWorld(991, 10, 12, null, null, -1),
        }, 7, 8, 3, SceneMap);

        public Dictionary<int, VehicleEntry> Real = new();
        public Dictionary<int, int> Flags = new(), Vars = new();
        public Dictionary<int, VehicleEntry> Shown = new();
        public int Map, Riding = VehicleLogic.FootId;
        public bool AirshipFlagSet;

        public int Get(int index) => Vars.GetValueOrDefault(index);
        public void Set(int index, int value) => Vars[index] = value;

        private static int FlagOf(int id) => id switch
        {
            Canoe => CanoeFlag, VehicleLogic.ShipId => ShipFlag, VehicleLogic.AirshipId => AirshipFlag, _ => FootFlag,
        };

        /// <summary>A save that owns the ship (parked at a world port on a layer depth the old code could not
        /// keep: A21 part 4) and the canoe, NOT the airship.</summary>
        public static StayGame NoAirship() => new()
        {
            Real = new()
            {
                [Canoe] = new VehicleEntry(-1, 1000, 1000, 0, 0, true),
                [VehicleLogic.ShipId] = new VehicleEntry(1, 145, 162, 199, 4, true),
                [VehicleLogic.AirshipId] = new VehicleEntry(-1, 1000, 1000, 0, 0, false),
            },
            Flags = new() { [CanoeFlag] = 1, [ShipFlag] = 1, [AirshipFlag] = 0, [FootFlag] = 1 },
            Map = 921,
        };

        public (Dictionary<int, VehicleEntry>, Dictionary<int, int>) Base() => (new(Real), new(Flags));

        public StayGame Save() => new()
        {
            Real = new(Real), Flags = new(Flags), Vars = new(Vars), Map = Map, Riding = Riding, AirshipFlagSet = AirshipFlagSet,
        };

        /// <summary>FieldController.MapSetup: the legacy repair, the plan, then SetData from the clone.</summary>
        public StayPlan Enter(int map)
        {
            Map = map;
            if (Stay.Legacy(this, map, Real[VehicleLogic.ShipId], Real[VehicleLogic.AirshipId]) is var (ship, airship))
            {
                Real[VehicleLogic.ShipId] = ship;
                Real[VehicleLogic.AirshipId] = airship;
                Flags[ShipFlag] = ship.Owned ? 1 : 0;
                Flags[AirshipFlag] = airship.Owned ? 1 : 0;
            }
            StayPlan plan = Stay.OnMapSetup(this, map, Riding, AirshipFlagSet && Stay.IsSmallWorld(map));
            if (plan.Dismount)
            {
                Riding = VehicleLogic.FootId;
            }
            Shown.Clear();
            foreach (var (id, real) in Real)
            {
                VehicleEntry e = Stay.Lend(this, map, id) ?? real;
                bool owned = Flags[FlagOf(id)] != 0 || Stay.OwnedForStay(e.MapId, id);
                if (e.MapId == map && owned)
                {
                    Shown[id] = e;
                }
            }
            return plan;
        }

        /// <summary>The party boards a shown vehicle and takes it to a cell (ChangeTransportation, then the
        /// upload FF1 PR runs on landing, a save and a map change).</summary>
        public void Ride(int id, int x, int y, int layerZ = VehicleLogic.UpperLayerZ)
        {
            Riding = id;
            Shown[id] = Shown[id] with { X = x, Y = y, LayerZ = layerZ };
            Upload();
        }

        public void Upload()
        {
            foreach (var (id, e) in Shown)
            {
                if (!Stay.Divert(this, id, e))
                {
                    Real[id] = e with { Owned = Real[id].Owned };
                }
            }
        }
    }

    private static void AssertBaseUntouched((Dictionary<int, VehicleEntry> Real, Dictionary<int, int> Flags) before, StayGame g)
    {
        Assert.Equal(before.Real, g.Real);
        Assert.Equal(before.Flags, g.Flags);
    }

    [Fact]
    public void ASmallWorldsShipAndAirshipAreLentToFF1PRWithoutWritingTheSave()
    {
        var g = StayGame.NoAirship();
        var before = g.Base();
        g.Enter(990);
        // the ship at its berth, owned for the stay; no airship until the oasis
        Assert.Equal(new VehicleEntry(990, 50, 60, VehicleLogic.UpperLayerZ, SmallWorldStay.BerthDirection, true), g.Shown[VehicleLogic.ShipId]);
        Assert.False(g.Shown.ContainsKey(VehicleLogic.AirshipId));
        // the oasis: the scene reloads the floor, and the airship waits too, owned while 518 stays 0
        g.AirshipFlagSet = true;
        g.Enter(990);
        Assert.Equal(new VehicleEntry(990, 70, 80, VehicleLogic.UpperLayerZ, SmallWorldStay.BerthDirection, true), g.Shown[VehicleLogic.AirshipId]);
        // sail, land, fly: FF1 PR's write-backs go to the stay
        g.Ride(VehicleLogic.ShipId, 30, 31);
        g.Ride(VehicleLogic.AirshipId, 5, 6, 49);
        AssertBaseUntouched(before, g);
        // set up again (after a battle): left where the party took them
        g.Enter(990);
        Assert.Equal((30, 31), (g.Shown[VehicleLogic.ShipId].X, g.Shown[VehicleLogic.ShipId].Y));
        Assert.Equal((5, 6, 49), (g.Shown[VehicleLogic.AirshipId].X, g.Shown[VehicleLogic.AirshipId].Y, g.Shown[VehicleLogic.AirshipId].LayerZ));
        // a place that does not fit the variables leaves the vehicle where it last fitted, nothing else
        g.Ride(VehicleLogic.ShipId, 300, 31);
        g.Enter(990);
        Assert.Equal((30, 31), (g.Shown[VehicleLogic.ShipId].X, g.Shown[VehicleLogic.ShipId].Y));
        AssertBaseUntouched(before, g);
    }

    // the oasis scene plays on a map of its own, then the palm's floor is set up again: the ship is where the
    // player left it (Dawn of Souls' 0x7C ShipPosi keeps it), not back at its berth
    [Fact]
    public void TheOasisSceneLeavesTheShipWhereThePlayerDockedIt()
    {
        var g = StayGame.NoAirship();
        var before = g.Base();
        g.Enter(990);
        g.Ride(VehicleLogic.ShipId, 52, 12);
        g.Riding = VehicleLogic.FootId;
        g.Enter(StayGame.SceneMap);
        Assert.Empty(g.Shown); // nothing of the stay on the scene's map
        g.AirshipFlagSet = true;
        g.Enter(990);
        Assert.Equal((52, 12), (g.Shown[VehicleLogic.ShipId].X, g.Shown[VehicleLogic.ShipId].Y));
        Assert.Equal((70, 80), (g.Shown[VehicleLogic.AirshipId].X, g.Shown[VehicleLogic.AirshipId].Y));
        AssertBaseUntouched(before, g);
    }

    // every way off a small world sets up another map: the stay ends, the party on foot, the save as it was
    [Theory]
    [InlineData("stairs on foot", 920, VehicleLogic.FootId)]
    [InlineData("stairs by airship (0xD2)", 920, VehicleLogic.AirshipId)]
    [InlineData("a surface circle", 1, VehicleLogic.FootId)]
    [InlineData("Exit aboard the ship", 901, VehicleLogic.ShipId)]
    [InlineData("Teleport", 901, VehicleLogic.FootId)]
    [InlineData("Emergency Exit", 901, VehicleLogic.FootId)]
    [InlineData("a wipe-out (EventGotoMap to the entrance)", 901, VehicleLogic.FootId)]
    [InlineData("onto another small world", 929, VehicleLogic.FootId)]
    public void LeavingASmallWorldAnyWayLeavesTheSavesVehiclesAndFlagsAsTheyWere(string way, int to, int riding)
    {
        var g = StayGame.NoAirship();
        var before = g.Base();
        g.AirshipFlagSet = true;
        g.Enter(990);
        if (riding != VehicleLogic.FootId)
        {
            g.Ride(riding, 40, 41);
        }
        g.Upload(); // FF1 PR's write-back as the map changes
        StayPlan plan = g.Enter(to);
        Assert.True(plan.Dismount == (riding != VehicleLogic.FootId && !StayGame.Stay.IsSmallWorld(to)), way);
        AssertBaseUntouched(before, g);
        // nothing of the stay is shown on a normal map; the player's own ship is where it was
        if (!StayGame.Stay.IsSmallWorld(to))
        {
            Assert.Equal(0, g.Get(7) | g.Get(8) | g.Get(3));
            Assert.False(g.Shown.ContainsKey(VehicleLogic.AirshipId));
            Assert.Equal(1, g.Real[VehicleLogic.ShipId].MapId);
        }
    }

    [Fact]
    public void ASaveMadeOnASmallWorldHoldsTheTruthAndLoadsBackIntoTheStay()
    {
        var g = StayGame.NoAirship();
        var before = g.Base();
        g.AirshipFlagSet = true;
        g.Enter(990);
        g.Ride(VehicleLogic.AirshipId, 12, 13, 49);
        StayGame saved = g.Save();
        // on disk: the player's own vehicles and flags (518 = 0), the stay only in the mod's variables
        AssertBaseUntouched(before, saved);
        // the title screen, then the save loaded in a fresh launch: aboard where it was saved
        var loaded = saved.Save();
        loaded.Enter(990);
        Assert.Equal((12, 13), (loaded.Shown[VehicleLogic.AirshipId].X, loaded.Shown[VehicleLogic.AirshipId].Y));
        loaded.Enter(920);
        AssertBaseUntouched(before, loaded);
        // a load of another save while on one: that save's own state, nothing carried over
        var other = StayGame.NoAirship();
        other.Enter(other.Map);
        Assert.DoesNotContain(other.Vars, v => v.Value != 0);
    }

    [Fact]
    public void ASmallWorldStaySavedBeforeS4GetsThePlayersOwnVehiclesAndFlagsBack()
    {
        // the old build: the player's own ship and airship packed in the variables, the real entries and
        // release flags lent to 990 (518 = 1 for a player without the airship)
        var g = StayGame.NoAirship();
        var before = g.Base();
        var own = VehicleLogic.Pack(g.Real[VehicleLogic.ShipId] with { LayerZ = 49 }, g.Real[VehicleLogic.AirshipId])!.Value;
        g.Real[VehicleLogic.ShipId] = g.Real[VehicleLogic.ShipId] with { LayerZ = 49 };
        before = g.Base();
        g.Vars = new() { [7] = own.Ship, [8] = own.Airship, [3] = own.Extra };
        g.Real[VehicleLogic.ShipId] = new VehicleEntry(990, 33, 34, VehicleLogic.UpperLayerZ, 2, true);
        g.Real[VehicleLogic.AirshipId] = new VehicleEntry(990, 70, 80, VehicleLogic.UpperLayerZ, 2, true);
        g.Flags[StayGame.AirshipFlag] = 1;
        g.Enter(990);
        AssertBaseUntouched(before, g);
        // the stay goes on where the old build left it
        Assert.Equal((33, 34), (g.Shown[VehicleLogic.ShipId].X, g.Shown[VehicleLogic.ShipId].Y));
        Assert.True(g.Shown.ContainsKey(VehicleLogic.AirshipId));
        g.Enter(920);
        AssertBaseUntouched(before, g);
    }

    [Fact]
    public void DoorsOnAndOffASmallWorldKeepExitsReturnPoints()
    {
        var small = new HashSet<int> { 929, 990, 991 };
        var floors = new HashSet<int> { 920, 921, 929, 990, 991 };
        Assert.True(VehicleLogic.KeepsReturnPoints(921, 929, small, floors));   // stairs down onto a small world
        Assert.True(VehicleLogic.KeepsReturnPoints(929, 920, small, floors));   // its stairs down to the next floor
        Assert.False(VehicleLogic.KeepsReturnPoints(920, 921, small, floors));  // other floors: FF1 PR's rule (floor 1 each)
        Assert.False(VehicleLogic.KeepsReturnPoints(929, 1, small, floors));    // out to the real world: emptied, as FF1 PR does
        Assert.False(VehicleLogic.KeepsReturnPoints(1, 901, small, floors));    // the world door into an entrance pushes
    }

    [Theory] // a 3x2 floor with canoe cells at (1,0) and (1,1), as 0x7B's water
    [InlineData(1, 0, 1, 0, true)]   // standing on the water: an arrival, a load, back from a battle
    [InlineData(0, 0, 0, 0, false)]  // standing on land
    [InlineData(0, 0, 1, 0, false)]  // stepping onto the water: on foot until the step ends
    [InlineData(1, 0, 1, 1, true)]   // along the water
    [InlineData(1, 1, 2, 1, false)]  // stepping off it: on foot from the step's start
    [InlineData(5, 9, 5, 9, false)]  // outside the grid
    [InlineData(-1, 1, -1, 1, false)]
    public void ThePartyIsInTheCanoeWhereDawnOfSoulsDrawsIt(int x0, int y0, int x1, int y1, bool canoe) =>
        Assert.Equal(canoe, new CanoeFloor(3, ".c..c.").InCanoe((x0, y0), (x1, y1)));

    [Theory]
    [InlineData(0.1f, 2.4f, 0.2f)]
    [InlineData(0.2f, 1.2f, 0.2f)]
    public void ACanoeStepTakesAsLongAsAWalkedOne(float time, float pace, float walked) => Assert.Equal(walked, CanoePace.StepTime(time, pace), 4);

    [Fact]
    public void ASeedWhoseFloor0IsNotTheRolledOneIsNamedByWhatDiffers()
    {
        var seeded = VisitLogic.Floors(Dungeon(), 77)[0];
        Assert.Empty(VisitLogic.Floor0Differences(seeded, seeded));
        var rolled = seeded with { Start = seeded.Start + 1, ChestMask = seeded.ChestMask ^ 1 };
        Assert.Equal(new[] { "start", "mask" }, VisitLogic.Floor0Differences(rolled, seeded));
        Assert.Equal(new[] { "map" }, VisitLogic.Floor0Differences(seeded with { Map = 927 }, seeded));
    }

    [Fact]
    public void AFloorIsNamedByItsPlaceInTheVisitAndASideMapByThePartysFloor()
    {
        DungeonData d = Dungeon();
        List<FloorRoll> floors = VisitLogic.Floors(d, 77);
        var visit = new VisitState(d.Index, 1, 77);
        Assert.Equal(floors.Count - 1, VisitLogic.NamedFloor(d, visit, floors[^1].Map));
        Assert.Equal(1, VisitLogic.NamedFloor(d, visit, 904));
        Assert.Equal("MSG_MAP_NAME_SOC_B02", VisitLogic.FloorNameKey(1));
        Assert.Equal("MSG_MAP_NAME_SOC_B40", VisitLogic.FloorNameKey(39));
    }

    [Fact]
    public void ASafeMapsNameIsItsFloorsMarkedAndAnEntranceKeepsItsOwn()
    {
        DungeonData d = Dungeon();
        List<FloorRoll> floors = VisitLogic.Floors(d, 77);
        int last = floors[^1].Map;
        var visit = new VisitState(d.Index, 1, 77);
        var entrances = new HashSet<int> { d.Entrance, 901 };
        var safe = new HashSet<int> { last, 904, d.Entrance, 901 };
        Assert.Equal($"MSG_MAP_NAME_SOC_B{floors.Count:00}_SAFE", VisitLogic.NameKey(d, visit, last, entrances, safe));
        Assert.Equal("MSG_MAP_NAME_SOC_B02_SAFE", VisitLogic.NameKey(d, visit, 904, entrances, safe)); // a side map: the party's floor
        Assert.Equal("MSG_MAP_NAME_SOC_B01", VisitLogic.NameKey(d, visit, floors[0].Map, entrances, safe));
        Assert.Null(VisitLogic.NameKey(d, visit, d.Entrance, entrances, safe));
        Assert.Null(VisitLogic.NameKey(d, visit, 901, entrances, safe)); // another dungeon's, after a visit here
    }

    // the game's row, read in its key_gps bundle: found, "/", total, two digits each, up to 672
    private static readonly NumberRow Row = new(new Box(0, 540), new Box(540, 54), new Box(593, 32), new Box(618, 54));

    [Theory]
    [InlineData("3", "14", 540, 54, 593, 618, 54)] // the game's own
    [InlineData("0", "141", 513, 54, 566, 591, 81)]
    [InlineData("100", "141", 486, 81, 566, 591, 81)]
    public void ARowOfThreeDigitsGrowsToTheLeftAndIsTheGamesAgainForTheNextPlace(
        string found, string total, float foundX, float foundWidth, float separatorX, float totalX, float totalWidth)
    {
        NumberRow fit = NumberRoom.Fit(Row, found, total, false);
        Assert.Equal(
            new NumberRow(Row.Label, new Box(foundX, foundWidth), new Box(separatorX, 32), new Box(totalX, totalWidth)), fit);
        Assert.Equal(fit, NumberRoom.Fit(fit, found, total, false));
        Assert.Equal(Row, NumberRoom.Fit(fit, "9", "20", false));
    }

    [Fact]
    public void AStackedRowKeepsItsLengthAndTheLabelGivesTheRoom()
    {
        NumberRow fit = NumberRoom.Fit(Row, "100", "141", true);
        Assert.Equal(new NumberRow(new Box(0, 486), new Box(540, 81), Row.Separator, new Box(618, 81)), fit);
        Assert.Equal(Row, NumberRoom.Fit(fit, "9", "20", true));
    }
}
