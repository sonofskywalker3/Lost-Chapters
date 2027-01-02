using System;
using System.Collections.Generic;

namespace SoulOfChaos.Core;

/// <summary>A vehicle's entry in the save's owned vehicles (FF1 PR's OwnedTransportationData): its map,
/// its saved position (a cell, and the z-order of its layer), its direction, and whether it is owned
/// (its release flag).</summary>
public readonly record struct VehicleEntry(int MapId, int X, int Y, int LayerZ, int Direction, bool Owned);

/// <summary>
/// Vehicle entries packed into ScenarioVariables (game-free part of Vehicles.cs). Two formats share the
/// three variables (scripts/soc_flags.py VEHICLE_VARS): a small-world stay (<see cref="SmallWorldStay"/>,
/// marked by <see cref="StayBit"/>), and the LEGACY format of builds before 2026-12-01, which kept
/// the player's own ship and airship aside there while it lent FF1 PR's real entries and release flags
/// to the small world (<see cref="Pack"/>, <see cref="Unpack"/>, marked by the kept bit): read only to
/// repair a save made then.
///
/// Units, read in FF1 PR 1.2.1.0's code (GameAssembly.dll): TransportationController.SetData places a
/// vehicle at SaveMapManager.ParseEntityPosition(saved Position), which is
/// FieldController.ConvertCellPositionToWorldPosition (IMapAccessor slot 3): the saved x and y are a
/// CELL (x right, y down from the map's top-left), and z is the layer's z-order
/// (MapUtility.GetOnLayerZOrderByLayer: layer 9 -> 349, 10 -> 249, 11 -> 149, 12 -> 49, read back by
/// SaveMapManager.ParseEntityLayer). TransportationEnabled stores its cell argument as x and y unchanged.
/// </summary>
public static class VehicleLogic
{
    public const int FootId = 1, AirshipId = 3, ShipId = 4; // transportation.csv
    public const int CellPixels = 16;
    public const float CellCentre = 8f, Half = 0.5f, TopRow = 1f;
    // MapUtility.GetOnLayerZOrderByLayer's results, a code each (0: no layer)
    private static readonly int[] LayerZs = { 0, 349, 249, 149, 49 };
    public const int UpperLayerZ = 149; // LayerSetting.Layers.UpperLayer (11), where FF1 PR's ship event puts it

    private const int CellBits = 8, MapBits = 10, LayerBits = 3, DirectionBits = 8;
    private const int MapShift = 2 * CellBits, LayerShift = MapShift + MapBits, KeptBit = LayerShift + LayerBits;
    /// <summary>Marks a variable holding a small-world stay's vehicle (bit 30; the legacy kept bit is 29).</summary>
    public const int StayBit = 1 << (KeptBit + 1);
    private const int CellMask = (1 << CellBits) - 1, MapMask = (1 << MapBits) - 1, LayerMask = (1 << LayerBits) - 1;
    private const int DirectionMask = (1 << DirectionBits) - 1;
    private const int ShipOwnedBit = 2 * DirectionBits, AirshipOwnedBit = ShipOwnedBit + 1;

    /// <summary>A cell's centre in the map's local units, as FieldController.ConvertCellPositionToWorldPosition
    /// (constants 0.5, 1, 16 and 8 read in the code); <paramref name="width"/> and <paramref name="height"/>
    /// are the map's collision layer's.</summary>
    public static (float X, float Y) CellToLocal(int x, int y, int width, int height) =>
        ((x - width * Half) * CellPixels + CellCentre, (height * Half - TopRow - y) * CellPixels + CellCentre);

    /// <summary>The cell under a local position (the inverse of <see cref="CellToLocal"/>).</summary>
    public static (int X, int Y) LocalToCell(float x, float y, int width, int height) =>
        ((int)Math.Round((x - CellCentre) / CellPixels + width * Half),
         (int)Math.Round(height * Half - TopRow - (y - CellCentre) / CellPixels));

    /// <summary>The party is riding the ship or the airship.</summary>
    public static bool Rides(int transportationId) => transportationId == ShipId || transportationId == AirshipId;

    /// <summary>The legacy format: a build before 2026-12-01 kept the player's own vehicles in the variables.</summary>
    public static bool IsKept(int shipVar) => (shipVar & (1 << KeptBit)) != 0;

    /// <summary>The variables holding the ship and airship entries (ship, airship, directions and owned
    /// flags); null when an entry does not fit (a cell past 255, a map past 1023, an unknown layer).</summary>
    public static (int Ship, int Airship, int Extra)? Pack(VehicleEntry ship, VehicleEntry airship)
    {
        int? s = Kept(PackPlace(ship)), a = Kept(PackPlace(airship));
        if (s == null || a == null || !FitsDirection(ship.Direction) || !FitsDirection(airship.Direction))
        {
            return null;
        }
        int extra = ship.Direction | (airship.Direction << DirectionBits)
            | (ship.Owned ? 1 << ShipOwnedBit : 0) | (airship.Owned ? 1 << AirshipOwnedBit : 0);
        return (s.Value, a.Value, extra);
    }

    /// <summary>The ship and airship entries kept by <see cref="Pack"/>.</summary>
    public static (VehicleEntry Ship, VehicleEntry Airship) Unpack(int ship, int airship, int extra) =>
        (UnpackPlace(ship, extra & DirectionMask, (extra & (1 << ShipOwnedBit)) != 0),
         UnpackPlace(airship, (extra >> DirectionBits) & DirectionMask, (extra & (1 << AirshipOwnedBit)) != 0));

    private static int? Kept(int? place) => place == null ? null : place | (1 << KeptBit);

    /// <summary>A vehicle's place (map, cell, layer) in one variable's low 29 bits; null when it does not fit.</summary>
    public static int? PackPlace(VehicleEntry e)
    {
        if (e.MapId == NowhereMap && e.X == NowhereCell && e.Y == NowhereCell && e.LayerZ == NowhereZ)
        {
            return NowhereCode << LayerShift;
        }
        int layer = Array.IndexOf(LayerZs, e.LayerZ);
        if (layer < 0 || e.X < 0 || e.X > CellMask || e.Y < 0 || e.Y > CellMask || e.MapId < 0 || e.MapId > MapMask
            || !FitsDirection(e.Direction))
        {
            return null;
        }
        return e.X | (e.Y << CellBits) | (e.MapId << MapShift) | (layer << LayerShift);
    }

    /// <summary>The entry <see cref="PackPlace"/> packed, with its direction and owned state.</summary>
    public static VehicleEntry UnpackPlace(int v, int direction, bool owned) =>
        ((v >> LayerShift) & LayerMask) == NowhereCode
            ? new VehicleEntry(NowhereMap, NowhereCell, NowhereCell, NowhereZ, direction, owned)
            : new(
        (v >> MapShift) & MapMask,
        v & CellMask,
        (v >> CellBits) & CellMask,
        LayerZs[Math.Min((v >> LayerShift) & LayerMask, LayerZs.Length - 1)],
        direction,
        owned);

    public const int DirectionShift = DirectionBits, DirectionField = DirectionMask;

    private static bool FitsDirection(int d) => d >= 0 && d <= DirectionMask;

    // a vehicle the save holds on no map: map -1 at (1000, 1000), z 0 (seen 2026-12-01: an owned ship
    // that has never been moved), kept as its own layer code
    public const int NowhereMap = -1, NowhereCell = 1000, NowhereZ = 0;
    private const int NowhereCode = LayerMask;

    /// <summary>
    /// Whether a door from map <paramref name="from"/> to <paramref name="to"/> must leave FF1 PR's Exit/Teleport
    /// return points as they are. The small worlds are FF1 PR world areas, so FF1 PR's door would empty the
    /// stack on the way in (TelepoCache.RemoveAll) and push the small world's point on the way out to a deeper
    /// floor (StackCache); Dawn of Souls' exits there keep its warp-back stack (0x7FFF), so it still holds the
    /// world door the party came in by, and a wipe-out (ROM 0x08057164, which leaves the stack alone) puts the
    /// party on the entrance with Exit and Teleport going back to that door. A door from a small world to any map
    /// that is not a Soul of Chaos floor (none is built) runs FF1 PR's own rule.
    /// </summary>
    public static bool KeepsReturnPoints(int from, int to, IReadOnlySet<int> smallWorlds, IReadOnlySet<int> socFloors) =>
        smallWorlds.Contains(to) || (smallWorlds.Contains(from) && socFloors.Contains(to));
}
