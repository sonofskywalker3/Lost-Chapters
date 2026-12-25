using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using HarmonyLib;
using Last.Entity.Field;
using Last.Management;
using Last.Map;
using SoulOfChaos.Core;
using UnityEngine;

namespace SoulOfChaos;

/// <summary>
/// After the oasis scene the party stands where it touched the palm, facing it, as on Dawn of Souls (0x23D1's
/// 0x7B keeps the place). The scene plays on a map of its own, and its script leads back to one arrival
/// point; each open side of the palm has a point (visits.json "small_worlds", "returns"), and the one the party
/// left from is given to <c>LoadData.NextMapData</c>, the hook Visits.cs uses for script stairs.
/// </summary>
internal static class OasisReturn
{
    private const string DataFile = "visits.json";
    private static readonly Dictionary<int, (int Width, int Height, Dictionary<(int X, int Y), int> Points)> worlds = new();
    private static int sceneMap = -1;
    private static (int Map, int Point)? left;

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, DataFile);
        if (!File.Exists(path) || !Load(File.ReadAllText(path)))
        {
            Plugin.Log.LogWarning("oasis: no arrival points round the palms in visits.json: the party comes back below the palm");
            return;
        }
        harmony.Patch(
            AccessTools.Method(typeof(LoadData), nameof(LoadData.NextMapData), new[] { typeof(int), typeof(int), typeof(ViewType) }),
            prefix: new HarmonyMethod(typeof(OasisReturn), nameof(NextMapPrefix)));
        Plugin.Log.LogInfo($"oasis: the party comes back to its own side of the palm on {worlds.Count} small worlds");
    }

    private static bool Load(string json)
    {
        using JsonDocument doc = JsonDocument.Parse(json);
        if (!doc.RootElement.TryGetProperty("small_worlds", out JsonElement small))
        {
            return false;
        }
        sceneMap = small.GetProperty("scene").GetInt32();
        foreach (JsonElement m in small.GetProperty("maps").EnumerateArray())
        {
            if (!m.TryGetProperty("returns", out JsonElement returns))
            {
                continue;
            }
            var points = new Dictionary<(int X, int Y), int>();
            foreach (JsonElement r in returns.EnumerateArray())
            {
                points[(r[0].GetInt32(), r[1].GetInt32())] = r[2].GetInt32();
            }
            worlds[m.GetProperty("map").GetInt32()] = (m.GetProperty("width").GetInt32(), m.GetProperty("height").GetInt32(), points);
        }
        return worlds.Count > 0;
    }

    private static void NextMapPrefix(int mapId, ref int point)
    {
        try
        {
            int from = UserDataManager.Instance()?.CurrentMapId ?? -1;
            if (mapId == sceneMap)
            {
                // the scene's own second part changes from the scene's map to itself: the place stays kept
                if (from != sceneMap)
                {
                    bool world = worlds.TryGetValue(from, out var w);
                    (int X, int Y)? cell = world ? PartyCell(w.Width, w.Height) : null;
                    left = cell is (int, int) at && w.Points.TryGetValue(at, out int side) ? (from, side) : null;
                    Plugin.Log.LogInfo($"oasis: map {from} left for the scene from {cell?.ToString() ?? "an unknown cell"}, "
                        + $"back at point {left?.Point.ToString() ?? "of the script"}");
                }
                return;
            }
            if (from == sceneMap && left is (int, int) back && back.Map == mapId)
            {
                point = back.Point;
            }
            left = null;
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"oasis: {e}");
        }
    }

    /// <summary>The party's cell while the palm's event runs. The event switches the party's object off, so a search
    /// of the scene does not find it; the field's controller still holds it.</summary>
    private static (int X, int Y)? PartyCell(int width, int height)
    {
        FieldPlayer? player = UnityEngine.Object.FindObjectOfType<FieldMap>()?.fieldController?.player;
        if (player == null)
        {
            return null;
        }
        Vector3 at = player.transform.localPosition;
        return VehicleLogic.LocalToCell(at.x, at.y, width, height);
    }
}
