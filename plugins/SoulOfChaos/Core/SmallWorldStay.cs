using System.Collections.Generic;

namespace SoulOfChaos.Core;

/// <summary>The mod's ScenarioVariables (FF1 PR's DataStorage, or a test's dictionary).</summary>
public interface IStayVars
{
    int Get(int index);
    void Set(int index, int value);
}

/// <summary>A small world (visits.json "small_worlds"): its map, the ship's berth, the airship's cell (if any)
/// and the floor's Soul of Chaos flag that puts it there.</summary>
public sealed record SmallWorld(int Map, int Ship0, int Ship1, int? Air0, int? Air1, int AirFlag);

/// <summary>What the plugin does as a map is set up: put the party on foot once the map is up.</summary>
public readonly record struct StayPlan(bool Dismount);

/// <summary>
/// Hellfire's small worlds have a ship (and on one of them an airship) of their own, for the stay only.
/// They are the mod's own state, kept in three ScenarioVariables, and FF1 PR's save
/// state is never written for them:
/// <list type="bullet">
/// <item>FF1 PR sets a map's vehicles up from a CLONE of the save's owned list
/// (UserDataManager.GetOwnedTransportationsClone, read in its code; the clone is deep: OwnedTransportationData.Clone
/// copies its SaveTransportationData). On a small world the clone's ship and airship entries are the stay's
/// (<see cref="Lend"/>); the save's own list is not touched.</item>
/// <item>Ownership is the vehicle's release flag (TreasureFlag1 516-519), read only through
/// OwnedTransportationData.Enable, whose two callers are the map set-up (TransportationController.SetData,
/// SetupContentMappingData). An entry standing on a small world answers owned (<see cref="OwnedForStay"/>):
/// the flag is never written.</item>
/// <item>FF1 PR writes moved vehicles back through UserDataManager.SetTransportationData (on boarding, landing,
/// a save and a map change). An entry standing on a small world goes into the stay's variables instead
/// (<see cref="Divert"/>), so the save's list never holds a small world.</item>
/// </list>
/// Leaving by any way (stairs, a circle, Exit, Teleport, Emergency Exit, a wipe-out) sets up another map
/// (the oasis scene's excepted, which returns here), which
/// clears the stay; the title screen and a load drop memory. Base state was never changed, so nothing is
/// given back. A save made during the stay holds the player's true vehicles and flags, plus the stay.
/// </summary>
public sealed class SmallWorldStay
{
    private readonly Dictionary<int, SmallWorld> worlds = new();
    private readonly int shipVar, airshipVar, extraVar, sceneMap;
    // FF1 PR's own ship event (SystemCall EnableTransportationShip) faces the ship this way
    public const int BerthDirection = 2;

    public SmallWorldStay(IEnumerable<SmallWorld> worlds, int shipVar, int airshipVar, int extraVar, int sceneMap)
    {
        foreach (SmallWorld w in worlds)
        {
            this.worlds[w.Map] = w;
        }
        (this.shipVar, this.airshipVar, this.extraVar, this.sceneMap) = (shipVar, airshipVar, extraVar, sceneMap);
    }

    public int Count => worlds.Count;
    public bool IsSmallWorld(int map) => worlds.ContainsKey(map);
    public SmallWorld? World(int map) => worlds.GetValueOrDefault(map);

    /// <summary>The stay's ship or airship entry, if it has one.</summary>
    public VehicleEntry? Entry(IStayVars v, int id)
    {
        int packed = v.Get(id == VehicleLogic.ShipId ? shipVar : airshipVar);
        if ((packed & VehicleLogic.StayBit) == 0 || (id != VehicleLogic.ShipId && id != VehicleLogic.AirshipId))
        {
            return null;
        }
        int extra = v.Get(extraVar);
        int direction = id == VehicleLogic.ShipId ? extra & VehicleLogic.DirectionField
            : (extra >> VehicleLogic.DirectionShift) & VehicleLogic.DirectionField;
        return VehicleLogic.UnpackPlace(packed & ~VehicleLogic.StayBit, direction, true);
    }

    /// <summary>As map <paramref name="map"/> is set up, before FF1 PR reads the vehicles: on a small world the
    /// ship waits at its berth unless the stay already has it on this map (moved there, or saved there), and so
    /// does the airship once <paramref name="airshipFlag"/> is set; on any other map the stay ends, and a party
    /// still riding goes on foot. The oasis scene's map is no other map: the scene goes straight back to the
    /// small world, and the ship stays where the player left it (Dawn of Souls' 0x7C ShipPosi).</summary>
    public StayPlan OnMapSetup(IStayVars v, int map, int riding, bool airshipFlag)
    {
        if (map == sceneMap)
        {
            return new StayPlan(false);
        }
        VehicleEntry? ship = Entry(v, VehicleLogic.ShipId), airship = Entry(v, VehicleLogic.AirshipId);
        if (!worlds.TryGetValue(map, out SmallWorld? w))
        {
            bool staying = ship != null || airship != null;
            Clear(v);
            return new StayPlan(staying && VehicleLogic.Rides(riding));
        }
        if (ship?.MapId != map)
        {
            ship = new VehicleEntry(map, w.Ship0, w.Ship1, VehicleLogic.UpperLayerZ, BerthDirection, true);
        }
        if (airship?.MapId != map)
        {
            airship = airshipFlag && w.Air0 is int ax && w.Air1 is int ay
                ? new VehicleEntry(map, ax, ay, VehicleLogic.UpperLayerZ, BerthDirection, true)
                : null;
        }
        Clear(v);
        Keep(v, VehicleLogic.ShipId, ship.Value);
        if (airship is VehicleEntry a)
        {
            Keep(v, VehicleLogic.AirshipId, a);
        }
        return new StayPlan(false);
    }

    /// <summary>The entry FF1 PR's clone of the owned list gets for vehicle <paramref name="id"/> while the party is
    /// on <paramref name="currentMap"/>; null: the save's own entry, unchanged.</summary>
    public VehicleEntry? Lend(IStayVars v, int currentMap, int id) =>
        worlds.ContainsKey(currentMap) && Entry(v, id) is VehicleEntry e && e.MapId == currentMap ? e : null;

    /// <summary>Whether a vehicle entry is owned for the stay: it stands on a small world (only lent entries do).</summary>
    public bool OwnedForStay(int entryMap, int id) =>
        worlds.ContainsKey(entryMap) && (id == VehicleLogic.ShipId || id == VehicleLogic.AirshipId);

    /// <summary>FF1 PR writes vehicle <paramref name="id"/> back to the save as <paramref name="uploaded"/>: true when
    /// it stands on a small world, kept in the stay instead (its place updated when it fits) and NOT written.</summary>
    public bool Divert(IStayVars v, int id, VehicleEntry uploaded)
    {
        if (!worlds.ContainsKey(uploaded.MapId))
        {
            return false;
        }
        if (id == VehicleLogic.ShipId || id == VehicleLogic.AirshipId)
        {
            Keep(v, id, uploaded);
        }
        return true;
    }

    /// <summary>A save made by a build before 2026-12-01 kept the player's own vehicles aside (<see cref="VehicleLogic.IsKept"/>) and
    /// lent the real entries and release flags to the small world. Returns the player's own entries to put back
    /// (the one repair of base state, Vehicles.cs), and turns real entries standing on <paramref name="map"/> into
    /// this stay's; null for any other save.</summary>
    public (VehicleEntry Ship, VehicleEntry Airship)? Legacy(IStayVars v, int map, VehicleEntry realShip, VehicleEntry realAirship)
    {
        if (!VehicleLogic.IsKept(v.Get(shipVar)))
        {
            return null;
        }
        var own = VehicleLogic.Unpack(v.Get(shipVar), v.Get(airshipVar), v.Get(extraVar));
        Clear(v);
        if (worlds.ContainsKey(map))
        {
            if (realShip.MapId == map)
            {
                Keep(v, VehicleLogic.ShipId, realShip);
            }
            if (realAirship.MapId == map)
            {
                Keep(v, VehicleLogic.AirshipId, realAirship);
            }
        }
        return own;
    }

    private void Clear(IStayVars v)
    {
        foreach (int i in new[] { shipVar, airshipVar, extraVar })
        {
            if (v.Get(i) != 0)
            {
                v.Set(i, 0);
            }
        }
    }

    // a place that does not fit the variable (a cell past 255, an unknown layer) leaves the stay's value as it is
    private void Keep(IStayVars v, int id, VehicleEntry e)
    {
        if (VehicleLogic.PackPlace(e) is not int place)
        {
            return;
        }
        bool ship = id == VehicleLogic.ShipId;
        v.Set(ship ? shipVar : airshipVar, place | VehicleLogic.StayBit);
        int extra = v.Get(extraVar);
        int shift = ship ? 0 : VehicleLogic.DirectionShift;
        extra = (extra & ~(VehicleLogic.DirectionField << shift)) | (e.Direction << shift);
        v.Set(extraVar, extra);
    }
}
