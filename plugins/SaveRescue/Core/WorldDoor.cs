using System.Collections.Generic;

namespace SaveRescue.Core;

/// <summary>
/// The way into a mod's dungeon from FF1 PR's world map (map 1): the dungeon's entrance map, the
/// point its exits lead back to, the world cell of that point and the vehicle the party stands there in
/// (Transportation01-04: 1 on foot, 2 canoe, 3 airship, 4 ship).
/// </summary>
/// <param name="Area">The dungeon's name key, which a save made inside carries as its area.</param>
/// <param name="ParkedFlag">The scenario flag the mod sets while the ship waits at the cell; 0 when no ship does.</param>
public sealed record WorldDoor(int Entrance, string Area, int WorldPoint, int X, int Y, int Vehicle, int ParkedFlag);

/// <summary>
/// The doors of the mods whose saves are rescued. Soul of Chaos: scripts/soc_dungeon.py world_door and visits.json
/// "ship_doors"; the four cells and the canoe and ship seen in the game on 1.2.1.0.
/// </summary>
public static class WorldDoors
{
    public const int Foot = 1, Canoe = 2, Ship = 4;
    public const int World = 1;

    public static readonly IReadOnlyList<WorldDoor> All = new[]
    {
        new WorldDoor(900, "MSG_MAP_NAME_SOC_01", 900, 127, 135, Foot, 0),  // Earthgift Shrine
        new WorldDoor(901, "MSG_MAP_NAME_SOC_02", 901, 88, 54, Foot, 0),    // Hellfire Chasm
        new WorldDoor(902, "MSG_MAP_NAME_SOC_03", 902, 91, 156, Ship, 661), // Lifespring Grotto, on the sea
        new WorldDoor(903, "MSG_MAP_NAME_SOC_04", 903, 197, 173, Canoe, 0), // Whisperwind Cove, on the river
    };

    /// <summary>South of Cornelia, where a new game starts: for a party whose way in is not known.</summary>
    public static readonly WorldDoor Fallback = new(0, "", 0, 145, 155, Foot, 0);
}
