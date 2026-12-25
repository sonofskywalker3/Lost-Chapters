namespace SoulOfChaos.Core;

/// <summary>The three kinds of save state the plugin writes (FF1 PR's DataStorage).</summary>
public enum StoreKind
{
    Scenario, // ScenarioFlag1 n: bit n of the 1024 scenario bits
    Treasure, // TreasureFlag1 n: bit n of the 1024 treasure bits
    Variable, // ScenarioVariable n (16 of them)
}

/// <summary>
/// FF1 PR's own save state, which the mod never writes. The bits and variables the game
/// uses, FF1 PR 1.2.1.0 export and code, read 2026-11-30 (scripts/soc_flags.py, its header):
/// scenario 0-49 (story, achievements, the fairy shop) and 901-927 (the world map's place flags);
/// treasure 0-255 (chests, scripts), 500-520 (chests 501-512; the warp cube, fairy, Oxyale and class
/// change; 516-519 the canoe, ship, airship and on-foot release flags) and 757, 761, 764; variables 0-2
/// (its scripts) and 4-6 (its Colosseum code).
/// </summary>
public static class BaseState
{
    private const int StoryLast = 49, PlaceFirst = 901, PlaceLast = 927;
    private const int ChestLast = 255, EventFirst = 500, EventLast = 520;
    private static readonly int[] LoneTreasure = { 757, 761, 764 };
    private const int ScriptVarLast = 2, ColosseumFirst = 4, ColosseumLast = 6;

    /// <summary>Whether <paramref name="index"/> of <paramref name="kind"/> is FF1 PR's own.</summary>
    public static bool IsBase(StoreKind kind, int index) => kind switch
    {
        StoreKind.Scenario => index <= StoryLast || (index >= PlaceFirst && index <= PlaceLast),
        StoreKind.Treasure => index <= ChestLast || (index >= EventFirst && index <= EventLast)
            || System.Array.IndexOf(LoneTreasure, index) >= 0,
        StoreKind.Variable => index <= ScriptVarLast || (index >= ColosseumFirst && index <= ColosseumLast),
        _ => true,
    };
}
