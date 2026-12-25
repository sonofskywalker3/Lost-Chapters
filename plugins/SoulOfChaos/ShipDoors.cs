using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using HarmonyLib;
using Last.Data.User;
using Last.Entity.Field;
using Last.Interpreter;
using Last.Management;
using Last.Map;
using SoulOfChaos.Core;
using UnityEngine;
using Object = UnityEngine.Object;

namespace SoulOfChaos;

/// <summary>
/// World doors Dawn of Souls' party reaches by ship (Lifespring's, at (91,155) on the sea). On
/// Dawn of Souls the ship sails onto the door's cell and the party goes in on foot; leaving, the party is
/// back aboard the ship on the cell below the door (seen in the
/// emulator). FF1 PR's door objects fire only for the walking party
/// (GotoMapEventEntity.CanEnter accepts a FieldPlayer or a companion, never a vehicle: read in
/// GameAssembly.dll 1.2.1.0), so:
///
/// 1. Entering: the first frame the party, riding the ship, stands on such a door's cell under the player's
///    control, the door's "parked" flag is set and the door's map change runs (EventProcedure.EventGotoMap,
///    the call a door makes) with the party still aboard, after putting the world's arrival point on the
///    Exit/Teleport cache as the door object would (without it Exit cast inside hung: 2026-12-01, b2w9). The flag comes first because FF1 PR autosaves as
///    the new map loads (found by review 2026-12-01, game-log-b2w7.txt). On the door's map, a party aboard
///    the ship (just arrived, or loaded from that autosave) steps off, and the ship's save entry is put on
///    the world's cell below the door. Stepping off on the world first left FF1 PR's map set-up throwing
///    in FilterManager.UseColorFilter every frame after the change (seen 2026-12-01);
///    going in aboard and stepping off after is what Vehicles.cs does when leaving a small world.
/// 2. Leaving: the door's "parked" flag (a mod scenario flag, so it lives in the save) says the ship waits
///    below the door. FF1 PR rewrites the ship's entry when it saves (a save made inside gave the entry no
///    map: seen 2026-12-01), so as the world map is set up with the flag set, the entry is put
///    on the arrival cell again; once the map is up the flag is cleared and a party arriving there on foot
///    boards the ship.
/// Data: visits.json "ship_doors" (scripts/soc_world.py ship_door).
/// </summary>
internal static class ShipDoors
{
    private const string DataFile = "visits.json";
    private const int ShipDirection = 1; // facing up, as it sailed in

    private sealed record Door(int World, int Width, int Height, int DoorX, int DoorY, int ArriveX, int ArriveY, int Map, int Point, int Parked, int WorldPoint);

    private static readonly List<Door> doors = new();
    private static Door? going;    // the door's map change is on its way: nothing until the party is off the world
    private static Door? parking;  // stepped off: the ship's entry goes below the door on the next frame
    private static Door? boarding; // the world is being set up with the ship below this door

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, DataFile);
        if (!File.Exists(path) || !Load(File.ReadAllText(path)))
        {
            Plugin.Log.LogInfo("ship doors: none in visits.json");
            return;
        }
        harmony.Patch(
            AccessTools.Method(typeof(FieldMap), nameof(FieldMap.LateUpdate)),
            postfix: new HarmonyMethod(typeof(ShipDoors), nameof(Tick)));
        // FieldController.TransportationDownloadData: the map's vehicles set up from the save's entries
        harmony.Patch(
            AccessTools.Method(typeof(FieldController), "TransportationDownloadData"),
            prefix: new HarmonyMethod(typeof(ShipDoors), nameof(DownloadPrefix)));
        Plugin.Log.LogInfo($"ship doors: {doors.Count} world doors taken by ship");
    }

    private static bool Load(string json)
    {
        using JsonDocument doc = JsonDocument.Parse(json);
        if (!doc.RootElement.TryGetProperty("ship_doors", out JsonElement list))
        {
            return false;
        }
        foreach (JsonElement d in list.EnumerateArray())
        {
            JsonElement door = d.GetProperty("door"), arrive = d.GetProperty("arrival");
            doors.Add(new Door(
                d.GetProperty("world").GetInt32(), d.GetProperty("width").GetInt32(), d.GetProperty("height").GetInt32(),
                door[0].GetInt32(), door[1].GetInt32(), arrive[0].GetInt32(), arrive[1].GetInt32(),
                d.GetProperty("map").GetInt32(), d.GetProperty("point").GetInt32(), d.GetProperty("parked_flag").GetInt32(), d.GetProperty("world_point").GetInt32()));
        }
        return doors.Count > 0;
    }

    private static OwnedTransportationData? ShipEntry()
    {
        var list = UserDataManager.Instance()?._OwnedTransportationList_k__BackingField;
        if (list == null)
        {
            return null;
        }
        for (int i = 0; i < list.Count; i++)
        {
            if (list[i]?.Id == VehicleLogic.ShipId)
            {
                return list[i];
            }
        }
        return null;
    }

    private static void Park(OwnedTransportationData ship, Door d)
    {
        ship.MapId = d.World;
        ship.Position = new Vector3(d.ArriveX, d.ArriveY, VehicleLogic.UpperLayerZ);
        ship.Direction = ShipDirection;
    }

    /// <summary>A map is being set up: on the world, the ship parked below a ship door is put there.</summary>
    private static void DownloadPrefix()
    {
        try
        {
            boarding = null;
            int map = UserDataManager.Instance()?.CurrentMapId ?? -1;
            OwnedTransportationData? ship = ShipEntry();
            DataStorage s = DataStorage.Instance;
            if (ship == null || s == null)
            {
                return;
            }
            foreach (Door d in doors)
            {
                if (d.World == map && s.Get(DataStorage.Category.kScenarioFlag1, d.Parked) != 0)
                {
                    Park(ship, d);
                    boarding = d;
                    Plugin.Log.LogInfo($"ship doors: the ship waits at {d.ArriveX},{d.ArriveY} below the door of map {d.Map}");
                    return;
                }
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"ship doors: map setup: {e}");
        }
    }

    private static (int X, int Y)? PartyCell(Door d)
    {
        FieldPlayer? player = Object.FindObjectOfType<FieldPlayer>();
        if (player == null)
        {
            return null;
        }
        Vector3 at = player.transform.localPosition;
        return VehicleLogic.LocalToCell(at.x, at.y, d.Width, d.Height);
    }

    private static void Tick(FieldMap __instance)
    {
        if (Loading.Now || doors.Count == 0)
        {
            return;
        }
        try
        {
            MainGame? game = Object.FindObjectOfType<MainGame>();
            if (game == null || game.CurrentState<SubSceneManagerMainGame.State>() != SubSceneManagerMainGame.State.Player)
            {
                return;
            }
            int map = UserDataManager.Instance()?.CurrentMapId ?? -1;
            FieldController? fc = __instance.fieldController;
            if (fc == null)
            {
                return;
            }
            int riding = fc.transportation?.Last_Map_ITransportation_GetCurrentTransportationId() ?? VehicleLogic.FootId;
            if (going != null)
            {
                if (map == going.World)
                {
                    return;
                }
                going = null;
            }
            if (parking != null)
            {
                Door p = parking;
                parking = null;
                OwnedTransportationData? ship = ShipEntry();
                if (ship != null)
                {
                    Park(ship, p);
                    ModStorage.Set(DataStorage.Instance, DataStorage.Category.kScenarioFlag1, p.Parked, 1);
                    Plugin.Log.LogInfo($"ship doors: the ship waits at {p.ArriveX},{p.ArriveY} below the door (flag {p.Parked})");
                }
                return;
            }
            foreach (Door e in doors)
            {
                if (e.Map == map && riding == VehicleLogic.ShipId)
                {
                    fc.ChangeTransportation(VehicleLogic.FootId, true, false);
                    parking = e;
                    Plugin.Log.LogInfo($"ship doors: map {map}: the party steps off the ship");
                    return;
                }
            }
            if (boarding != null)
            {
                Door b = boarding;
                boarding = null;
                // the world has its ship again: from here FF1 PR keeps the entry itself
                ModStorage.Set(DataStorage.Instance, DataStorage.Category.kScenarioFlag1, b.Parked, 0);
                if (map == b.World && riding == VehicleLogic.FootId && PartyCell(b) == (b.ArriveX, b.ArriveY))
                {
                    fc.ChangeTransportation(VehicleLogic.ShipId, true, false);
                    Plugin.Log.LogInfo($"ship doors: back aboard the ship at {b.ArriveX},{b.ArriveY}");
                }
                return;
            }
            if (riding != VehicleLogic.ShipId)
            {
                return;
            }
            foreach (Door d in doors)
            {
                if (d.World != map || PartyCell(d) != (d.DoorX, d.DoorY) || game.eventProcedure == null)
                {
                    continue;
                }
                ModStorage.Set(DataStorage.Instance, DataStorage.Category.kScenarioFlag1, d.Parked, 1);
                going = d;
                // what the door object does: the world and its arrival point on the Exit/Teleport cache
                // the first place on the way out: Exit goes to the oldest entry, and nothing is left behind it
                fc.telepoCache?.RemoveAll();
                fc.telepoCache?.Add(d.World, d.WorldPoint);
                var load = new LoadData();
                load.NextMapData(d.Map, d.Point, ViewType.Normal);
                game.eventProcedure.EventGotoMap(load, false, false);
                Plugin.Log.LogInfo($"ship doors: the ship is at the door of map {d.Map}; the party goes in");
                return;
            }
        }
        catch (Exception e)
        {
            going = null;
            parking = null;
            boarding = null;
            Plugin.Log.LogError($"ship doors: {e}");
        }
    }
}
