using System;
using BepInEx;
using BepInEx.Logging;
using BepInEx.Unity.IL2CPP;
using FfprShared;
using HarmonyLib;
using Last.Data.Master;
using Last.Management;
using Last.Map;
using SaveRescue.Core;

namespace SaveRescue;

/// <summary>
/// Lets FF1 PR load a save made with a mod that is not there any more (<see cref="SaveEdit"/>). It needs no other
/// plugin and no data of the mod, is installed beside the mod and stays when the mod is taken out. With the
/// mod in place every map and item a save names is known, and it changes nothing.
/// </summary>
/// <remarks>
/// Every way FF1 PR 1.2.1.0 reads a save file (the list, a load from it, the autosave and the quick save) ends in
/// <c>SaveSlotData.CreateSlotListData</c>, and what is loaded later is what that object holds then. The texts are
/// changed there, in memory. A save (<c>SaveAsync</c>) makes a new slot out of the running game and writes that one
/// alone, so a file changes only when the player saves over it. (The upload of the slots in memory,
/// <c>CloudSaveClient</c>, belongs to the touch version's title screen.)
/// </remarks>
[BepInPlugin(Guid, "Save Rescue", "0.1.4")]
public class Plugin : BasePlugin
{
    public const string Guid = "sonofskywalker3.ffpr.saverescue";

    private const float ShowSeconds = 8f;
    private const int AnyContent = 62; // "Empty", which every game has
    private const int AnyCondition = 3; // critical (low HP), which every game has

    private static ManualLogSource log = null!;
    private static readonly Announcement announcement = new();

    public override void Load()
    {
        log = base.Log;
        var harmony = new Harmony(Guid);
        // the message's hooks first: a save is only ever changed when the player can be told
        harmony.Patch(
            AccessTools.Method(typeof(SaveMapManager), nameof(SaveMapManager.FromJson)),
            prefix: new HarmonyMethod(typeof(Plugin), nameof(LoadedPrefix)));
        MessageBand.Install(harmony);
        harmony.Patch(
            AccessTools.Method(typeof(FieldMap), nameof(FieldMap.UpdatePlayerStatePlay)),
            postfix: new HarmonyMethod(typeof(Plugin), nameof(PlayPostfix)));
        harmony.Patch(
            AccessTools.Method(typeof(SaveSlotData), nameof(SaveSlotData.CreateSlotListData)),
            prefix: new HarmonyMethod(typeof(Plugin), nameof(ReadPrefix)));
        log.LogInfo("ready: a save that names maps, items or conditions this game does not have is changed as it is read, not on disk");
    }

    private static void ReadPrefix(SaveSlotData __instance)
    {
        try
        {
            if (string.IsNullOrEmpty(__instance.UserData) || string.IsNullOrEmpty(__instance.MapData) || !GameTables.Ready)
            {
                return;
            }
            var save = new SaveTexts(__instance.UserData, __instance.MapData, __instance.DataStorage);
            if (SaveEdit.Rescue(save, GameTables.Instance) is not { } rescued)
            {
                return;
            }
            __instance.UserData = rescued.Texts.User;
            __instance.MapData = rescued.Texts.Map;
            __instance.DataStorage = rescued.Texts.Storage;
            log.LogWarning($"save {__instance.Id}: moved from map {rescued.MovedFrom}, removed [{string.Join(" ", rescued.Removed)}] (in memory only)");
        }
        catch (Exception e)
        {
            // the save stays as it was read
            log.LogError($"save {__instance.Id}: not changed: {e}");
        }
    }

    private static void LoadedPrefix(string __0)
    {
        try
        {
            announcement.Loaded(__0);
        }
        catch (Exception e)
        {
            log.LogError($"message not prepared: {e}");
        }
    }

    /// <summary>Each frame in which the party can be moved. Any earlier (<c>FieldController.EntitiesSetup</c>) a load is
    /// still at "Now Loading" and the message is lost (seen on 1.2.1.0).</summary>
    private static void PlayPostfix()
    {
        if (!announcement.Waiting || MessageBand.FreeWindow() is not { } window)
        {
            return;
        }
        try
        {
            if (announcement.Take(MessageBand.GameLanguage()) is { } text)
            {
                log.LogInfo($"told the player: {text.Replace("\n", " ")}");
                MessageBand.Show(window, text, ShowSeconds, e => log.LogError($"message shown without its band: {e}"));
            }
        }
        catch (Exception e)
        {
            log.LogError($"message not shown: {e}");
        }
    }

    private sealed class GameTables : IGameTables
    {
        internal static readonly GameTables Instance = new();

        /// <summary>Whether the tables are loaded: before that nothing at all would be known.</summary>
        internal static bool Ready => Instance.HasMap(WorldDoors.World) && Instance.HasContent(AnyContent)
            && Instance.HasCondition(AnyCondition);

        public bool HasContent(int id) => MasterManager.Instance?.GetData<Content>(id) != null;
        public bool HasMap(int id) => MasterManager.Instance?.GetData<Map>(id) != null;
        public bool HasCondition(int id) => MasterManager.Instance?.GetData<Condition>(id) != null;
    }
}
