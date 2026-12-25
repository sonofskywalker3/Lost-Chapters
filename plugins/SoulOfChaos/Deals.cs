using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using HarmonyLib;
using Last.Interpreter;
using Last.Management;
using SoulOfChaos.Core;

namespace SoulOfChaos;

/// <summary>
/// Dawn of Souls' per-visit deals (deals.json, scripts/soc_deals.py): a dealt NPC's script is a stub
/// whose ChangeScript names a placeholder; this answers it with the script the visit's deal gives
/// (DealLogic), so Feyhome's faeries, 0xB7's dwarves and the desert town's robots change roles
/// from one visit to the next as on Dawn of Souls.
/// </summary>
internal static class Deals
{
    private const string DealsFile = "deals.json";
    private const string PlaceholderEnd = "_dealt";
    private static readonly Dictionary<int, DealMap> maps = new();

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, DealsFile);
        if (!File.Exists(path))
        {
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            foreach (JsonProperty m in doc.RootElement.GetProperty("maps").EnumerateObject())
            {
                JsonElement e = m.Value;
                var configs = new List<IReadOnlyDictionary<string, string>>();
                if (e.TryGetProperty("configs", out JsonElement cs))
                {
                    foreach (JsonElement c in cs.EnumerateArray())
                    {
                        configs.Add(c.EnumerateObject().ToDictionary(p => p.Name, p => p.Value.GetString() ?? ""));
                    }
                }
                maps[int.Parse(m.Name)] = new DealMap(
                    Strings(e, "placeholders"),
                    Strings(e, "scripts"),
                    configs,
                    Strings(e, "per_npc").ToHashSet()
                );
            }
        }
        harmony.Patch(
            AccessTools.Method(typeof(Integrator), nameof(Integrator.ChangeScript)),
            prefix: new HarmonyMethod(typeof(Deals), nameof(ChangeScriptPrefix)) { priority = Priority.First }
        );
        Plugin.Log.LogInfo($"deals: {maps.Count} maps deal their NPCs' events each visit");
    }

    /// <summary>A map's deal (Reveals.cs finds which NPC holds an event this visit).</summary>
    internal static DealMap? MapOf(int map) => maps.TryGetValue(map, out DealMap? d) ? d : null;

    private static List<string> Strings(JsonElement e, string name) =>
        e.TryGetProperty(name, out JsonElement a) ? a.EnumerateArray().Select(x => x.GetString() ?? "").ToList() : new List<string>();

    private static void ChangeScriptPrefix(ref string scriptName)
    {
        try
        {
            if (scriptName == null || !scriptName.EndsWith(PlaceholderEnd, StringComparison.Ordinal))
            {
                return;
            }
            int map = UserDataManager.Instance()?.CurrentMapId ?? -1;
            if (!maps.TryGetValue(map, out DealMap? deal))
            {
                return;
            }
            uint seed = Visits.Current()?.Seed ?? 0;
            string? dealt = DealLogic.Answer(deal, scriptName, seed, map);
            if (dealt != null)
            {
                dealt = DealLogic.ForNpc(deal, dealt, scriptName);
                Plugin.Log.LogInfo($"deals: {scriptName} -> {dealt}");
                scriptName = dealt;
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"deals: {e}");
        }
    }
}
