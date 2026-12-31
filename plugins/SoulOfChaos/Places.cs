using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text.Json;
using HarmonyLib;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using Last.Data.Master;
using Last.Interpreter;
using Last.Management;
using Last.Map;
using Last.UI;
using SoulOfChaos.Core;
using MapPoint = Last.UI.GpsPoint;
using PointRow = Last.Data.Master.GpsPoint;

namespace SoulOfChaos;

/// <summary>
/// The four dungeons in the list of the map on the field, as marks on it and on the small map in the corner, once
/// the party has been to their entrance, inside or not, each with the treasures ever found there and in all
/// (Treasures.cs).
/// Their gps_point rows are none of the menu's places (display_flag 0), or the achievement for having been
/// everywhere would need them, and no treasure_box row counts their chests, or the chest achievements and the play
/// data's percentage would. So they are given to the two maps alone, as each is filled (FF1 PR 1.2.1.0, decompiled):
/// GpsMenuUIManager.Show takes the GpsData made for this one opening (SecondMenu.StartGpsMenu is its only caller),
/// and GpsOverlayController.SetGpsPointList the array it draws the small map's marks from
/// (MapUIManager.LoadGpsAsset). The achievements read the tables and the save, neither of which is touched.
/// "Has been there" is the flag the row names, which the entrance's script sets, for these maps as for the
/// bestiary's See Map. Data: visits.json "map_places", which scripts/soc_places.py leaves out when it is switched off.
/// </summary>
internal static class Places
{
    private const string VisitsFile = "visits.json", Key = "map_places";
    private static readonly Dictionary<int, int> rows = new(); // a dungeon's index -> its gps_point id

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, VisitsFile);
        if (!File.Exists(path))
        {
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            if (!doc.RootElement.TryGetProperty(Key, out JsonElement places))
            {
                return;
            }
            foreach (JsonProperty p in places.EnumerateObject())
            {
                rows[int.Parse(p.Name)] = p.Value.GetInt32();
            }
        }
        // the one given the data first; what follows it is not the same in every version of the game
        harmony.Patch(
            AccessTools.GetDeclaredMethods(typeof(GpsMenuUIManager)).Single(m =>
                m.Name == nameof(GpsMenuUIManager.Show) && m.GetParameters().FirstOrDefault()?.ParameterType == typeof(GpsData)),
            prefix: new HarmonyMethod(typeof(Places), nameof(ShowPrefix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(GpsOverlayController), nameof(GpsOverlayController.SetGpsPointList)),
            prefix: new HarmonyMethod(typeof(Places), nameof(CornerPrefix))
        );
    }

    private static void ShowPrefix(GpsData gpsData)
    {
        try
        {
            // UseMagic: a place is being chosen to be taken to, and nothing takes the party to these
            if (gpsData?.GpsPoints == null || gpsData.UseMagic)
            {
                return;
            }
            var said = new List<string>();
            gpsData.GpsPoints = WithOwn(gpsData.GpsPoints, (point, dungeon) =>
            {
                TreasureCount chests = Treasures.Count(dungeon);
                MapPoint.SetupTreasureBox(point, chests.Total, chests.Found);
                said.Add($"{dungeon.Name} {chests.Found}/{chests.Total}");
            });
            if (said.Count > 0)
            {
                Plugin.Log.LogInfo($"places: on the map: {string.Join(", ", said)}");
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"places: {e}"); // the menu opens with the game's own
        }
    }

    /// <summary>The small map: marks only, it shows no numbers. Every map it is filled for is the world's
    /// (gps.csv).</summary>
    private static void CornerPrefix(ref Il2CppReferenceArray<MapPoint> __0)
    {
        try
        {
            if (__0 == null)
            {
                return;
            }
            int before = __0.Length;
            __0 = WithOwn(__0, (_, _) => { });
            if (__0.Length > before)
            {
                Plugin.Log.LogInfo($"places: {__0.Length - before} on the small map");
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"places: small map: {e}");
        }
    }

    /// <summary>The points and, after them, the dungeons the party has been to; the same array when there is none.</summary>
    private static Il2CppReferenceArray<MapPoint> WithOwn(Il2CppReferenceArray<MapPoint> given, Action<MapPoint, DungeonData> fill)
    {
        if (DataStorage.Instance == null)
        {
            return given;
        }
        MasterManager master = MasterManager.Instance;
        List<MapPoint> points = given.ToList();
        var there = points.Where(p => p != null).Select(p => p.Id).ToHashSet();
        foreach (var (index, id) in PlaceLogic.ToAdd(rows, there, id =>
            master.GetData<PointRow>(id) is { } row && MapUIManager.GetGpsPointFlag(row.MapFlag)))
        {
            if (Visits.Dungeon(index) is not { } dungeon)
            {
                continue;
            }
            var point = new MapPoint(master.GetData<PointRow>(id));
            Initialize(point, master);
            fill(point, dungeon);
            points.Add(point);
        }
        return points.Count == given.Length ? given : new Il2CppReferenceArray<MapPoint>(points.ToArray());
    }

    /// <summary>Has the game give the point its name, as a place that is shown. The Store's 1.2.1.0 wants the areas
    /// and the flag; Steam's of 2023 wants the maps as well, before them, and its 1.2.0 has not the Store's. So the
    /// method is looked up in the running game, and given what it asks for.</summary>
    private static void Initialize(MapPoint point, MasterManager master)
    {
        var values = new Dictionary<Type, Func<object?>>
        {
            [typeof(Il2CppSystem.Collections.Generic.Dictionary<int, Map>)] = () => master.GetList<Map>(),
            [typeof(Il2CppSystem.Collections.Generic.Dictionary<int, Area>)] = () => master.GetList<Area>(),
            [typeof(bool)] = () => true,
        };
        List<MethodInfo> offered = AccessTools.GetDeclaredMethods(typeof(MapPoint))
            .Where(m => m.Name == nameof(MapPoint.Initialize) && m.GetParameters().Any(p => p.ParameterType == typeof(Il2CppSystem.Collections.Generic.Dictionary<int, Area>)))
            .ToList();
        foreach (MethodInfo method in offered)
        {
            if (GameFit.Arguments(method, values) is { } arguments)
            {
                method.Invoke(point, arguments);
                return;
            }
        }
        throw new MissingMethodException($"this game's GpsPoint.Initialize is another: {string.Join("; ", offered)}");
    }
}
