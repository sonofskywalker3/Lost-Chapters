using System;
using BepInEx.Unity.IL2CPP;
using FfprShared;
using HarmonyLib;
using Last.Management;
using Last.Map;
using SoulOfChaos.Core;

namespace SoulOfChaos;

/// <summary>
/// When Mod Saves is not installed,
/// one log line and one plain message at the first Soul of Chaos map of a launch (<see cref="ModSavesWarning"/>).
/// The message fades out by itself, so it never stops the player (<see cref="MessageBand"/>).
/// </summary>
internal static class SaveWarning
{
    private const float ShowSeconds = 8f;
    private static ModSavesWarning warning = new();

    /// <param name="treatAsAbsent">The test switch (config Testing/TreatModSavesAsAbsent): warn as if Mod Saves were
    /// absent while it stays installed, so the game check never runs without it (and never near the real saves).</param>
    internal static void Install(Harmony harmony, bool treatAsAbsent)
    {
        warning = new ModSavesWarning(treatAsAbsent);
        if (treatAsAbsent)
        {
            Plugin.Log.LogWarning("mod saves: TEST SWITCH ON (Testing/TreatModSavesAsAbsent): Mod Saves is treated as absent");
        }
        MessageBand.Install(harmony);
        harmony.Patch(
            AccessTools.Method(typeof(FieldMap), nameof(FieldMap.UpdatePlayerStatePlay)),
            postfix: new HarmonyMethod(typeof(SaveWarning), nameof(PlayPostfix))
        );
    }

    private static bool ModSavesPresent() => ModSavesWarning.Present(IL2CPPChainloader.Instance.Plugins.Keys);

    /// <summary>Each frame in which the party can be moved. At a map's set-up a loaded save is still at "Now Loading",
    /// and the message would be lost (seen on 1.2.1.0 with Save Rescue's).</summary>
    private static void PlayPostfix()
    {
        if (warning.Asked || MessageBand.FreeWindow() is not { } window)
        {
            return;
        }
        try
        {
            int map = UserDataManager.Instance()?.CurrentMapId ?? -1;
            if (!warning.ShouldWarn(map, ModSavesPresent))
            {
                return;
            }
            Plugin.Log.LogWarning($"mod saves: not installed: Soul of Chaos saves go to the normal save set (warned at map {map})");
            string text = ModSavesWarning.Text(MessageBand.GameLanguage());
            MessageBand.Show(window, text, ShowSeconds, e => Plugin.Log.LogError($"mod saves: warning shown without its band: {e}"));
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"mod saves: warning not shown: {ex}");
        }
    }
}
