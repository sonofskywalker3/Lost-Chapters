using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Text.Json;
using HarmonyLib;
using Last.Management;
using Last.Battle;
using Last.Defaine.Master;
using Last.Entity.Field;
using Last.Interpreter;
using Last.Map;
using Last.Systems;
using Object = UnityEngine.Object;

namespace SoulOfChaos;

/// <summary>
/// Wiping out on a Soul of Chaos floor, as Dawn of Souls does it: no game over; every member is
/// revived with 1 HP and no ailments and the party is sent to the dungeon's entrance (HMS Jayne
/// engine/field.md: the field, past map 0x7B, revives with 1 HP and warps to the entrance; the
/// entrances themselves still give a game over). The builder writes which entrance each floor's
/// map id leads to (wipeout.json in the mod's Magicite folder).
/// </summary>
internal static class WipeOut
{
    private const string TableFile = "wipeout.json";
    private const int ReviveHp = 1;
    private static Dictionary<int, (int Map, int Point)> entrances = new();

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, TableFile);
        if (!File.Exists(path))
        {
            Plugin.Log.LogWarning($"no {TableFile}: a wipe-out on a Soul of Chaos floor is a game over");
            return;
        }
        string ab = Path.Combine(modFolder, AfterBattleFile);
        if (File.Exists(ab))
        {
            using JsonDocument abDoc = JsonDocument.Parse(File.ReadAllText(ab));
            foreach (JsonElement e in abDoc.RootElement.GetProperty("scripts").EnumerateArray())
            {
                afterBattle.Add(e.GetString() ?? "");
            }
        }
        using JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path));
        foreach (JsonProperty p in doc.RootElement.EnumerateObject())
        {
            JsonElement v = p.Value;
            entrances[int.Parse(p.Name)] = (v[0].GetInt32(), v[1].GetInt32());
        }
        foreach (Type t in new[] { typeof(FieldGameOverPopupManager), typeof(GameOverPopupManager) })
        {
            harmony.Patch(
                AccessTools.Method(t, nameof(FieldGameOverPopupManager.Open)),
                prefix: new HarmonyMethod(typeof(WipeOut), nameof(OpenPrefix))
            );
        }
        // a wipe-out in battle: the battle's own game over, not the field's popup (seen in FF1 PR
        // 1.2.1.0: the party killed in a random battle on Hellfire B8 was offered its latest
        // save). On these floors a lost battle ends as one the story lets the party lose does
        // (BattleFlagType.LoseEvent: BattleEndJugment.Execute, rva 0xAC58F0, then calls it Forced), the
        // game's own way back to the field; there the party is revived and sent to the entrance.
        // Leaving by the escape or game-over states instead sent the game to its title (tried).
        // The judgement itself is hooked, not the question it asks for that flag
        // (IsMatchBattleFlagTypes): whether that question is a call of its own, and comes after the
        // result, is up to how a version of the game was built.
        harmony.Patch(
            AccessTools.Method(typeof(BattleEndJugment), nameof(BattleEndJugment.Execute)),
            postfix: new HarmonyMethod(typeof(WipeOut), nameof(JudgedPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(BattleController), nameof(BattleController.StateChange)),
            prefix: new HarmonyMethod(typeof(WipeOut), nameof(StatePrefix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(MainGame), nameof(MainGame.Update)),
            postfix: new HarmonyMethod(typeof(WipeOut), nameof(MainGameUpdatePostfix))
        );
        // a lost boss battle must not run the boss's after-battle script (the next form's battle,
        // or the flag that marks the boss beaten and seals the way back): Dawn of Souls leaves the
        // boss where it is and sends the party to the entrance
        foreach (var (type, name) in new[] { (typeof(EventActionScript), nameof(EventActionScript.RunScript)), (typeof(Integrator), nameof(Integrator.ChangeScript)) })
        {
            harmony.Patch(AccessTools.Method(type, name), prefix: new HarmonyMethod(typeof(WipeOut), nameof(SkipAfterWipeOut)));
        }
        harmony.Patch(
            AccessTools.Method(typeof(Integrator), nameof(Integrator.ReserveScript)),
            prefix: new HarmonyMethod(typeof(WipeOut), nameof(SkipReserveAfterWipeOut))
        );
        Plugin.Log.LogInfo($"wipe-outs on {entrances.Count} Soul of Chaos floors go to their entrance");
    }

    private static (int Map, int Point)? pending;
    private static (int Map, int Point)? lost;  // a battle lost on a Soul of Chaos floor, until it ends

    /// <summary>Whether ``name`` is a boss's after-battle script (sc_soc_boss_NN_k).</summary>
    private static bool IsAfterBattle(string name) =>
        (name.StartsWith(BossScript, StringComparison.Ordinal) && name.LastIndexOf('_') > BossScript.Length)
        || afterBattle.Contains(name);

    // the translated events' after-battle parts (afterbattle.json, scripts/soc_dungeon.py)
    private static readonly HashSet<string> afterBattle = new(StringComparer.Ordinal);
    private const string AfterBattleFile = "afterbattle.json";

    private const string BossScript = "sc_soc_boss_";

    private const bool Trace = false;  // true logs battle states and script starts on these floors

    private static bool SkipAfterWipeOut(MethodBase __originalMethod, string scriptName, ref bool __result)
    {
        if (Trace && scriptName != null && scriptName.StartsWith("sc_soc", StringComparison.Ordinal))
        {
            Plugin.Log.LogInfo($"trace: {__originalMethod.Name}({scriptName}), pending {pending != null}");
        }
        if (pending == null || scriptName == null || !IsAfterBattle(scriptName))
        {
            return true;
        }
        Plugin.Log.LogInfo($"wiped out against a boss: {scriptName} not run ({__originalMethod.Name})");
        __result = false;
        return false;
    }

    private static Integrator? reserver;  // the interpreter that holds a boss's after-battle script

    private static bool SkipReserveAfterWipeOut(Integrator __instance, string name)
    {
        if (name != null && IsAfterBattle(name))
        {
            reserver = __instance;
        }
        if (Trace && name != null && name.StartsWith("sc_soc", StringComparison.Ordinal))
        {
            Plugin.Log.LogInfo($"trace: ReserveScript({name}), pending {pending != null}");
        }
        if (pending == null || name == null || !IsAfterBattle(name))
        {
            return true;
        }
        Plugin.Log.LogInfo($"wiped out against a boss: {name} not reserved");
        return false;
    }

    private static bool OnSocFloor(out (int Map, int Point) dest)
    {
        int map = UserDataManager.Instance()?.CurrentMapId ?? -1;
        return entrances.TryGetValue(map, out dest);
    }

    /// <summary>
    /// A lost battle that may be lost leaves the way a won one does (WinFadeOut: seen in FF1 PR
    /// 1.2.1.0); with every party member down, it is a wipe-out: to the entrance once on the field.
    /// </summary>
    private static void StatePrefix(ref BattleController.BattleState battleState)
    {
        if (!OnSocFloor(out var dest))
        {
            return;
        }
        if (Trace)
        {
            Plugin.Log.LogInfo($"trace: battle state {battleState}");
        }
        if (battleState == BattleController.BattleState.Init)
        {
            lost = null;  // a new battle
        }
        if (battleState == BattleController.BattleState.EscapeFadeOut)
        {
            // Dawn of Souls removes an event's monster (the forest soldiers, the water castle's undead,
            // king and queen) only on a win ("branch unless won"): a battle run from keeps it
            string? left = reserver?.reservedScript;
            if (left != null && afterBattle.Contains(left))
            {
                reserver!.CancelReservedScript();
                Plugin.Log.LogInfo($"ran from an event battle: {left} cancelled");
            }
            return;
        }
        if (battleState == BattleController.BattleState.LoseWait)
        {
            // the judgement was not caught: this is where the game over would begin. Only ResultStateMove (rva
            // 0xAB8DF0) asks for LoseWait, and for a Forced result it asks for WinFadeOut at the same spot, with
            // nothing done yet for either: from here on this is the same way out as the first mend's
            BattleEndJugment? judgement = BattlePlugManager.Instance()?.BattleEndJugment;
            if (judgement == null || judgement.resultType != BattleEndJugment.ResultType.Lose)
            {
                // not the way read in the game's code: its own game over is safer than half of ours
                Report.Say("wipe-out", () => $"wipe-out: left to the game's own game over (result {(judgement == null ? "missing" : judgement.resultType.ToString())})");
                return;
            }
            Lose(judgement, dest);
            battleState = BattleController.BattleState.WinFadeOut;
            Report.Say("wipe-out", () => "wipe-out: caught as the game over began");
        }
        if (battleState != BattleController.BattleState.WinFadeOut)
        {
            return;
        }
        BattlePlugManager? bm = BattlePlugManager.Instance();
        if (bm == null)
        {
            return;
        }
        if (lost is not { } where)
        {
            return;  // not a battle this plugin let the party lose
        }
        lost = null;
        dest = where;
        pending = dest;
        Curtain.BattleLost(where.Map);
        // the boss's after-battle script was reserved before the battle (the next form's battle,
        // or the flag that marks it beaten): a lost battle must not run it
        string? reserved = reserver?.reservedScript;
        if (reserved != null && IsAfterBattle(reserved))
        {
            reserver!.CancelReservedScript();
            Plugin.Log.LogInfo($"wiped out against a boss: {reserved} cancelled");
        }
        Plugin.Log.LogInfo($"wiped out in battle: to map {dest.Map} once back on the field");
    }

    /// <summary>On a Soul of Chaos floor, a battle may be lost without a game over. Only a lost one: a won or fled
    /// one keeps the game's own ending.</summary>
    private static void JudgedPostfix(BattleEndJugment __instance)
    {
        if (__instance.resultType != BattleEndJugment.ResultType.Lose)
        {
            return;
        }
        int map = UserDataManager.Instance()?.CurrentMapId ?? -1;
        if (OnSocFloor(out var dest))
        {
            Lose(__instance, dest);
        }
        Report.Say("wipe-out", () => $"battle lost on map {map}: {(lost == null ? "the game's own game over" : $"to map {dest.Map}")}");
    }

    private static void Lose(BattleEndJugment judgement, (int Map, int Point) dest)
    {
        judgement.resultType = BattleEndJugment.ResultType.Forced;
        lost = dest;
    }

    /// <summary>Back on the field after such a battle: to the entrance.</summary>
    private static void MainGameUpdatePostfix(MainGame __instance)
    {
        if (pending is not { } dest || Object.FindObjectOfType<FieldPlayer>() == null)
        {
            return;
        }
        if (BattlePlugManager.Instance()?.IsBattle() == true)
        {
            return;
        }
        // only once the field is back in the player's hands: a map change during the battle's
        // fade back sent the game to its title (seen in FF1 PR 1.2.1.0)
        try
        {
            if (__instance.CurrentState<SubSceneManagerMainGame.State>() != SubSceneManagerMainGame.State.Player)
            {
                return;
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogWarning($"wipe-out: main state: {e.Message}");
            return;
        }
        EventProcedure? procedure = __instance.eventProcedure;
        if (procedure == null)
        {
            return;
        }
        pending = null;
        Revive();
        var load = new LoadData();
        load.NextMapData(dest.Map, dest.Point, ViewType.Normal);
        procedure.EventGotoMap(load, false, false);
        Plugin.Log.LogInfo($"after the wipe-out: revived at {ReviveHp} HP, to map {dest.Map}");
        Report.Say("wipe-out", () => $"after the wipe-out: revived at {ReviveHp} HP, to map {dest.Map}");
    }

    private static void Revive()
    {
        foreach (var c in UserDataManager.Instance().Last_Management_OwnedCharacterClient_IOwnedCharacterClient_GetOwnedCharacterList())
        {
            c.Parameter.CurrentConditionList.Clear();
            c.Parameter.CurrentHP = ReviveHp;
        }
    }

    /// <summary>Instead of the game-over popup on a Soul of Chaos floor: revive, go to the entrance.</summary>
    private static bool OpenPrefix()
    {
        int map = UserDataManager.Instance()?.CurrentMapId ?? -1;
        if (!entrances.TryGetValue(map, out var dest))
        {
            return true;
        }
        EventProcedure? procedure = Object.FindObjectOfType<MainGame>()?.eventProcedure;
        if (procedure == null)
        {
            return true;
        }
        Revive();
        var load = new LoadData();
        load.NextMapData(dest.Map, dest.Point, ViewType.Normal);
        procedure.EventGotoMap(load, false, false);
        Plugin.Log.LogInfo($"wiped out on map {map}: revived at {ReviveHp} HP, to map {dest.Map}");
        return false;
    }
}
