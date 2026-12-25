using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using HarmonyLib;
using Last.Management;
using SoulOfChaos.Core;

namespace SoulOfChaos;

/// <summary>
/// Rivertown's item shop sells by depth, as on Dawn of Souls: its map record names no shop (0xFFFF)
/// and the game opens shop 40 + the visit's floor counter / 10 (ROM 0x0805B410-0x0805B440). The
/// keeper names shop 40's product group; a prefix on <c>ShopUIManager.Open</c>, which every shop
/// of FF1 PR 1.2.1.0 opens through, swaps in the group of the visit's depth (visits.json
/// <c>depth_shops</c>). Off a visit the keeper's own group stands.
/// </summary>
internal static class Shops
{
    private const string DataFile = "visits.json";
    private static readonly Dictionary<int, (IReadOnlyList<int> Groups, int FloorsEach)> byDepth = new();

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, DataFile);
        if (!File.Exists(path))
        {
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            if (!doc.RootElement.TryGetProperty("depth_shops", out JsonElement shops))
            {
                return;
            }
            foreach (JsonProperty s in shops.EnumerateObject())
            {
                byDepth[int.Parse(s.Name)] = (
                    s.Value.GetProperty("groups").EnumerateArray().Select(g => g.GetInt32()).ToList(),
                    s.Value.GetProperty("floors_each").GetInt32()
                );
            }
        }
        if (byDepth.Count == 0)
        {
            return;
        }
        harmony.Patch(
            AccessTools.Method(typeof(ShopUIManager), nameof(ShopUIManager.Open)),
            prefix: new HarmonyMethod(typeof(Shops), nameof(OpenPrefix))
        );
        Plugin.Log.LogInfo($"shops: {byDepth.Count} shop(s) sell by depth");
    }

    private static void OpenPrefix(ref int groupId)
    {
        try
        {
            if (!byDepth.TryGetValue(groupId, out var shop))
            {
                return;
            }
            VisitState? visit = Visits.Current();
            if (visit == null)
            {
                return;
            }
            int chosen = VisitLogic.DepthGroup(shop.Groups, shop.FloorsEach, visit.Floor);
            Plugin.Log.LogInfo($"shops: B{visit.Floor + 1}: group {chosen} for {groupId}");
            groupId = chosen;
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"shops: {e}");
        }
    }
}
