using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using HarmonyLib;
using Last.Battle;
using Last.Management;
using Last.Entity.Field;
using Last.Map;
using SoulOfChaos.Core;
using Object = UnityEngine.Object;

namespace SoulOfChaos;

/// <summary>
/// Encounters on the Soul of Chaos maps by the maps' own data (Dawn of Souls' cells), on FF1 PR's own
/// encounter system: which cells can start a battle, the forced-battle cells, each kind of cell's monster
/// table (visits.json, scripts/soc_cells.py; a small world's sea cells name the sea table, met while
/// sailing as on Dawn of Souls). Whether a step on a cell that can
/// roll starts a battle is FF1 PR's own countdown, with the map's encounter rate (only
/// actors that need a new mechanic get one).
/// </summary>
internal static class Battles
{
    private const string DataFile = "visits.json";
    private static readonly Dictionary<int, int[]> stepRates = new();
    // a map's cells: which can start a battle, at which rate, from which table (scripts/soc_cells.py)
    private sealed record CellKind(int[] Rate, string? Table, bool Forced);
    private sealed record MapCells(int Width, string Cells, List<CellKind> Kinds);
    private static readonly Dictionary<int, MapCells> cells = new();
    private const char NoBattle = '.';
    private const int LogLimit = 20;

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, DataFile);
        if (!File.Exists(path))
        {
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            JsonElement root = doc.RootElement;
            if (root.TryGetProperty("step_rates", out JsonElement rates))
            {
                foreach (JsonProperty m in rates.EnumerateObject())
                {
                    stepRates[int.Parse(m.Name)] = m.Value.EnumerateArray().Select(e => e.GetInt32()).ToArray();
                }
            }
            if (root.TryGetProperty("cells", out JsonElement cellData))
            {
                foreach (JsonProperty m in cellData.EnumerateObject())
                {
                    cells[int.Parse(m.Name)] = new MapCells(
                        m.Value.GetProperty("width").GetInt32(),
                        m.Value.GetProperty("cells").GetString() ?? "",
                        m.Value.GetProperty("kinds").EnumerateArray().Select(k => new CellKind(
                            k.GetProperty("rate").EnumerateArray().Select(e => e.GetInt32()).ToArray(),
                            k.GetProperty("table").ValueKind == JsonValueKind.String ? k.GetProperty("table").GetString() : null,
                            k.GetProperty("forced").GetBoolean()
                        )).ToList()
                    );
                }
            }
        }
        harmony.Patch(
            AccessTools.Method(typeof(EncounterLot), nameof(EncounterLot.Shuffle)),
            postfix: new HarmonyMethod(typeof(Battles), nameof(ShufflePostfix))
        );
        // FF1 PR decides a step's battle as the step begins: FootMonitoring.ImmediatelyBeforeMoveingAction
        // calls EncounterLot.CheckEncount only when battles are on, the vehicle allows them and the
        // cell is not in an exclusion area (read in its code); the battle starts on arrival. The cell
        // stepped onto is the entity's destination (destPos). Dawn of Souls' rules decide just before.
        harmony.Patch(
            AccessTools.Method(typeof(EncounterLot), nameof(EncounterLot.CheckEncount)),
            prefix: new HarmonyMethod(typeof(Battles), nameof(StepPrefix))
        );
        Plugin.Log.LogInfo($"battles: Dawn of Souls' battle cells, forced cells and tables on {stepRates.Count} maps, FF1 PR's own countdown");
    }

    // FF1 PR (seen in 1.2.1.0; the FF6 kit's notes on the shared engine agree): a move counter gains
    // the map row's subtract_steps each step; past a threshold (drawn by Shuffle after a battle) a step
    // starts a battle, the set's rates summing to 1000. SetRestoreData(counter, threshold) sets both.
    // On a Soul of Chaos floor FF1 PR's own countdown decides (with the map's encounter rate); a cell that
    // cannot start a battle puts the threshold out of reach and keeps the countdown for the next cell
    // that can, and a forced-battle cell puts the counter past a threshold of 0.
    private const int Unreachable = 1_000_000;
    private static string? pendingTable; // the table of the cell that started the battle (null: the map's)
    private static int pendingMap = -1;

    /// <summary>The table the battle about to start draws from on <paramref name="map"/>, when its cell
    /// names one (null for the map's own). Read, not taken: FF1 PR asks for the battle's party twice
    /// and fights the second answer (seen 2026-12-01: the sea's party drawn, then the map's own fought);
    /// the next step or the battle's end (ShufflePostfix) clears it.</summary>
    internal static string? TakeTableFor(int map) => map == pendingMap ? pendingTable : null;

    /// <summary>After a battle (the game's re-roll of its threshold).</summary>
    private static void ShufflePostfix(EncounterLot __instance)
    {
        // FF1 PR's own new threshold stands (its countdown decides the next battle);
        // nothing is held from cells that cannot roll
        pendingTable = null;
        held = null;
    }

    /// <summary>A step onto cell (<paramref name="mapX"/>, <paramref name="mapY"/>) of a Soul of Chaos map:
    /// whether it can start a battle, and whether it does, by Dawn of Souls' rules.</summary>
    private static void StepPrefix(EncounterLot __instance, FieldEntity entity)
    {
        try
        {
            FieldController? controller = Object.FindObjectOfType<FieldMap>()?.fieldController;
            if (__instance == null || controller == null || entity == null)
            {
                return;
            }
            UnityEngine.Vector3 cell = controller.ConvertWorldPositionToCellPosition(entity.destPos);
            int mapX = (int)System.Math.Round(cell.x), mapY = (int)System.Math.Round(cell.y);
            int here = UserDataManager.Instance()?.CurrentMapId ?? -1;
            pendingTable = null;
            if (!stepRates.TryGetValue(here, out int[]? rates))
            {
                if (__instance.GetSubtractSteps() >= Unreachable)
                {
                    // left a Soul of Chaos floor from a cell that cannot roll: the countdown goes on
                    if (held is (int count, int threshold))
                    {
                        __instance.SetRestoreData(count, threshold);
                    }
                    else
                    {
                        __instance.Shuffle();
                    }
                    held = null;
                }
                return;
            }
            bool forced = false;
            string? table = null;
            if (cells.TryGetValue(here, out MapCells? map))
            {
                int i = mapY * map.Width + mapX;
                bool inside = mapX >= 0 && mapX < map.Width && mapY >= 0 && i < map.Cells.Length;
                char c = inside ? map.Cells[i] : NoBattle;
                if (c == NoBattle)
                {
                    // this step cannot roll, nor count: FF1 PR's countdown is kept for the next step that can
                    int steps = __instance.GetSubtractSteps();
                    if (steps < Unreachable)
                    {
                        held = (__instance.GetMoveCount(), steps);
                    }
                    __instance.SetRestoreData(0, Unreachable);
                    return;
                }
                CellKind kind = map.Kinds[c - 'a'];
                table = kind.Table;
                forced = kind.Forced;
            }
            if (stepLogs++ < StepLogLimit)
            {
                Plugin.Log.LogInfo($"battles: map {here} cell {mapX},{mapY}: count {__instance.GetMoveCount()} of {__instance.GetSubtractSteps()}");
            }
            pendingMap = here;
            pendingTable = table;  // the cell's own monster table, if the game starts a battle here
            if (forced)
            {
                __instance.SetRestoreData(1, 0);
                Plugin.Log.LogInfo($"battles: map {here} cell {mapX},{mapY}: a forced battle");
            }
            else if (__instance.GetSubtractSteps() >= Unreachable)
            {
                // back on a cell that can roll: FF1 PR's own countdown goes on where it stood
                if (held is (int count, int threshold))
                {
                    __instance.SetRestoreData(count, threshold);
                }
                else
                {
                    __instance.Shuffle();  // a fresh countdown
                }
                held = null;
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"battles: step: {e}");
        }
    }

    // FF1 PR's countdown (move counter, threshold) while the party is on cells that cannot roll
    private static (int Count, int Threshold)? held;
    private static int stepLogs;
    private const int StepLogLimit = 40;

    /// <summary>The party is on a Soul of Chaos map (Dawn of Souls' battle rules apply to every monster
    /// met there, the reused base monsters too).</summary>
    internal static bool OnSocMap() => Visits.DungeonOf(UserDataManager.Instance()?.CurrentMapId ?? -1) >= 0;
}
