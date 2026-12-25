using HarmonyLib;
using Last.Management;
using Last.Map;

namespace SoulOfChaos;

/// <summary>
/// Whether a file is being loaded over the running game (the field menu's Load, a game over's). The field goes on
/// being drawn, and its LateUpdate called, while FF1 PR 1.2.1.0 swaps the save under it: SaveSlotManager's
/// GotoLoadSaveData has UserDataManager.FromJsonAsync refill the party, the bag and the current map's number on
/// another thread, over several frames, then puts the file's flags in and asks for its map. Until that map is
/// set up the lists may change while they are read, and the flags, the map number and the field drawn need not be of
/// one save: nothing that runs every frame may read or write the save then.
/// </summary>
internal static class Loading
{
    internal static bool Now { get; private set; }

    internal static void Install(Harmony harmony)
    {
        harmony.Patch(
            AccessTools.Method(typeof(FieldController), nameof(FieldController.MapSetup)),
            prefix: new HarmonyMethod(typeof(Loading), nameof(MapUp)) { priority = Priority.First });
        // a load that failed leaves the party on its old map: the wait ends as soon as it can be moved
        harmony.Patch(
            AccessTools.Method(typeof(FieldMap), nameof(FieldMap.UpdatePlayerStatePlay)),
            prefix: new HarmonyMethod(typeof(Loading), nameof(InPlay)) { priority = Priority.First });
        harmony.Patch(
            AccessTools.Method(typeof(SaveSlotManager), nameof(SaveSlotManager.GotoLoadSaveData)),
            prefix: new HarmonyMethod(typeof(Loading), nameof(Begin)) { priority = Priority.First });
    }

    /// <summary>With no slot the game logs an error and stays where it is.</summary>
    private static void Begin(object[] __args)
    {
        if (__args.Length > 0 && __args[0] != null)
        {
            Now = true;
            Plugin.Log.LogInfo("loading: a file is loaded over this game; the field's parts wait");
        }
    }

    private static void MapUp() => End("its map is set up");

    private static void InPlay() => End("no map came, the party is in play again");

    private static void End(string why)
    {
        if (Now)
        {
            Now = false;
            Plugin.Log.LogInfo($"loading: over: {why}");
        }
    }
}
