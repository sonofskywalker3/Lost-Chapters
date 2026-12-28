using System;
using FfprShared;
using HarmonyLib;
using Last.Battle;
using Last.Entity.Field;
using Last.Interpreter;
using Last.Management;
using Last.Map;
using SoulOfChaos.Core;

namespace SoulOfChaos;

/// <summary>
/// The part of <see cref="Report"/> that follows the game: every change of map, the battles and events of the mod's
/// maps, where the party was when something went wrong, and the message in the game when the mod did not start whole.
/// </summary>
internal static class ReportPlay
{
    private const int FramesBetweenCells = 30; // the party's cell is only for the "where" of a problem
    private const float ShowSeconds = 12f;

    private const int MostFaults = 3; // a hook that runs each frame may not fail each frame

    private static int map = -1, party, frames, faults;
    private static string cell = "", script = "";
    private static bool told, languageSaid;

    internal static void InstallPlaces(Harmony harmony) => harmony.Patch(
        AccessTools.Method(typeof(FieldMap), nameof(FieldMap.UpdatePlayerStatePlay)),
        postfix: new HarmonyMethod(typeof(ReportPlay), nameof(PlayPostfix)));

    /// <summary>The field's events start in EventRunScript; ChangeScript is only one script handing over to another.</summary>
    internal static void InstallEvents(Harmony harmony)
    {
        harmony.Patch(
            AccessTools.Method(typeof(EventProcedure), nameof(EventProcedure.EventRunScript)),
            prefix: new HarmonyMethod(typeof(ReportPlay), nameof(ScriptStarts)));
        harmony.Patch(
            AccessTools.Method(typeof(Integrator), nameof(Integrator.ChangeScript)),
            postfix: new HarmonyMethod(typeof(ReportPlay), nameof(ScriptStarts)));
    }

    /// <summary>Talking to someone who runs no script starts no event: without a line of its own, a talk that goes
    /// wrong would leave the log silent. The game asks RequestEntityAction for whatever stands in front of the party when
    /// the button is pressed, before anything is done with it (FieldPlayerKeyController.OnKeyDown, 1.2.1.0).</summary>
    internal static void InstallTalks(Harmony harmony) => harmony.Patch(
        AccessTools.Method(typeof(EventProcedure), nameof(EventProcedure.RequestEntityAction)),
        prefix: new HarmonyMethod(typeof(ReportPlay), nameof(TalkPrefix)));

    internal static void InstallBattles(Harmony harmony) => harmony.Patch(
        AccessTools.Method(typeof(BattleController), nameof(BattleController.StateChange)),
        postfix: new HarmonyMethod(typeof(ReportPlay), nameof(BattlePostfix)));

    /// <summary>Told in the game: at the first moment the party can move, as Mod Saves' absence is (SaveWarning.cs).</summary>
    internal static void InstallMessage(Harmony harmony, bool bandInstalled)
    {
        if (!bandInstalled)
        {
            MessageBand.Install(harmony);
        }
        harmony.Patch(
            AccessTools.Method(typeof(FieldMap), nameof(FieldMap.UpdatePlayerStatePlay)),
            postfix: new HarmonyMethod(typeof(ReportPlay), nameof(TellPostfix)));
    }

    private static bool OnModMap => map >= ModSavesWarning.FirstSocMap;

    private static void SetWhere() =>
        Report.Where = $"map {map}{cell}{(party > 0 ? $", in battle with party {party}" : "")}{(script.Length > 0 ? $", last event {script}" : "")}";

    /// <summary>Each frame in which the party can be moved.</summary>
    private static void PlayPostfix(FieldMap __instance)
    {
        if (faults >= MostFaults)
        {
            return;
        }
        try
        {
            int here = UserDataManager.Instance()?.CurrentMapId ?? -1;
            if (here != map)
            {
                int from = map;
                (map, cell, script, frames) = (here, "", "", 0);
                Report.NewMap();
                Report.Say("map", () => $"map {here}{(from < 0 ? "" : $" (from {from})")}");
                SetWhere();
            }
            if (party > 0)
            {
                Report.Say("battle", () => $"battle with party {party} over");
                party = 0;
                SetWhere();
            }
            if (frames++ % FramesBetweenCells == 0)
            {
                SayLanguage();
                UnityEngine.Vector3? at = __instance.fieldController is { } field && field.player is { } player
                    ? field.ConvertWorldPositionToCellPosition(player.transform.position)
                    : null;
                cell = at is { } c ? $" cell {c.x:0},{c.y:0}" : "";
                SetWhere();
            }
        }
        catch (Exception e)
        {
            faults++;
            Plugin.Log.LogError($"log: places: {e}");
        }
    }

    private static void SayLanguage()
    {
        if (!languageSaid)
        {
            languageSaid = true;
            Report.Say("language", () => $"language of the game: {(Last.Data.Parameters.Language)MessageBand.GameLanguage()}");
        }
    }

    private static void ScriptStarts(string scriptName)
    {
        try
        {
            if (OnModMap && !string.IsNullOrEmpty(scriptName) && scriptName != script)
            {
                script = scriptName;
                Report.Say("event", () => $"event {scriptName}");
                SetWhere();
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"log: events: {e}");
        }
    }

    private static void TalkPrefix(FieldEntity entity)
    {
        try
        {
            if (!OnModMap || entity?.Property?.TryCast<PropertyEvent>() is not { ScriptId: 0 } o)
            {
                return;
            }
            string talk = $"talk to {o.Name} (object {o.EntityId})";
            if (talk != script)
            {
                script = talk;
                string says = o.TryCast<PropertyTalk>()?.MessageKey is { Length: > 0 } key ? $", line {key}" : "";
                Report.Say("event", () => $"{talk} on map {map}, party at{cell}: no script, action {o.ActionId}{says}");
                SetWhere();
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"log: talks: {e}");
        }
    }

    private static void BattlePostfix()
    {
        try
        {
            // a boss's next form is another party without the field in between. BattlePlugManager has a MonsterParty of its
            // own, which FF1 PR never fills (1.2.1.0): the party is the InstantiateManager's
            if (OnModMap && BattlePlugManager.Instance() is { } battle && battle.IsBattle()
                && battle.InstantiateManager?.GetMonsterParty() is { } monsters && monsters.Id != party)
            {
                party = monsters.Id;
                Report.Say("battle", () => $"battle with party {party}");
                SetWhere();
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"log: battles: {e}");
        }
    }

    private static void TellPostfix()
    {
        if (told)
        {
            return;
        }
        try
        {
            if (MessageBand.FreeWindow() is not { } window)
            {
                return;
            }
            told = true;
            if (Report.Result.Message(MessageBand.GameLanguage()) is { } text)
            {
                MessageBand.Show(window, text, ShowSeconds, e => Plugin.Log.LogError($"log: message shown without its band: {e}"));
                Plugin.Log.LogInfo($"log: told the player to send {PlayerLog.FileName}");
            }
        }
        catch (Exception e)
        {
            told = true; // each frame comes by here
            Plugin.Log.LogError($"log: message not shown: {e}");
        }
    }
}
