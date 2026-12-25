using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using HarmonyLib;
using Last.Data.User;
using Last.Interpreter;
using Last.Management;
using Last.Map;
using SoulOfChaos.Core;
using UnityEngine;

namespace SoulOfChaos;

/// <summary>
/// Vehicles on a Soul of Chaos floor, on FF1 PR's own vehicle system. Hellfire's small worlds
/// (0x95, 0xD2, 0xD3) are built as worlds (scripts/soc_world.py: an area of map_type 0, attribute and
/// vehicle layers), so FF1 PR's boarding, sailing and landing code runs there. Two things more:
///
/// 1. FF1 PR then looks up a sky picture under the map's name (BirdViewController.SetSkyboxSprites), which
///    a floor has none of: the lookup throws and the map never finishes loading (seen in
///    the game). That exception is swallowed on Soul of Chaos maps (ids from
///    900); the sky (the airship's view) stays whatever it was. Likewise a map object that throws
///    when the takeoff sets it up for the bird's-eye view is left out of that view.
/// 2. A vehicle is set up on a map only when its owned entry is on that map as the map is set up
///    (FieldController.TransportationDownloadData; one placed later is not set up properly: seen
///    2026-12-01). On a small world the ship waits at the berth where Dawn of Souls' start-up script adds it,
///    and the airship too once the floor's Soul of Chaos flag 1 is set (the oasis). They are the mod's own
///    state (Core/SmallWorldStay.cs): FF1 PR is given them through its clone of the owned list and through
///    OwnedTransportationData.Enable, and its writes of them go to the mod's variables, so the save's own
///    vehicle list and release flags are never changed. On the first other map the stay ends
///    and a party still riding is put on foot. Data: visits.json "small_worlds".
/// </summary>
internal static class Vehicles
{
    private const int FirstSocMap = 900;
    // PR map = 780 + GBA map; the floor the Soul of Chaos flags belong to is kept as a GBA map id in
    // ScenarioFlag1 670-677, low bit first (scripts/soc_flags.py FLOOR_MARK_FIRST, seen 2026-12-01)
    private const int FirstPrMap = 780, FloorMarkFirst = 670, FloorMarkBits = 8;

    private static int FloorMark(DataStorage s)
    {
        int v = 0;
        for (int b = 0; b < FloorMarkBits; b++)
        {
            if (s.Get(DataStorage.Category.kScenarioFlag1, FloorMarkFirst + b) != 0)
            {
                v |= 1 << b;
            }
        }
        return v;
    }
    private const string MissingKey = "KeyNotFoundException";
    private const string DataFile = "visits.json";

    private static SmallWorldStay? stay;
    private static bool dismountPending;

    private sealed class Vars : IStayVars
    {
        private readonly DataStorage s;
        internal Vars(DataStorage s) => this.s = s;
        public int Get(int index) => s.Get(DataStorage.Category.kScenarioVariable, index);
        public void Set(int index, int value) => ModStorage.Set(s, DataStorage.Category.kScenarioVariable, index, value);
    }

    /// <summary>The first frame the new map is under the player's control: the party steps off.</summary>
    private static void DismountTick(FieldMap __instance)
    {
        if (Loading.Now || !dismountPending)
        {
            return;
        }
        try
        {
            MainGame? game = UnityEngine.Object.FindObjectOfType<MainGame>();
            if (game == null || game.CurrentState<SubSceneManagerMainGame.State>() != SubSceneManagerMainGame.State.Player)
            {
                return;
            }
            dismountPending = false;
            __instance.fieldController?.ChangeTransportation(VehicleLogic.FootId, true, false);
            Plugin.Log.LogInfo("vehicles: the party is on foot again");
        }
        catch (Exception e)
        {
            dismountPending = false;
            Plugin.Log.LogError($"vehicles: dismount: {e}");
        }
    }

    internal static void Install(Harmony harmony, string modFolder)
    {
        var target = AccessTools.Method(typeof(BirdViewController), nameof(BirdViewController.SetSkyboxSprites), new[] { typeof(string), typeof(bool) });
        if (target == null)
        {
            Plugin.Log.LogWarning("vehicles: SetSkyboxSprites(string, bool) not found");
        }
        else
        {
            harmony.Patch(
                target,
                prefix: new HarmonyMethod(typeof(Vehicles), nameof(SkyPrefix)),
                finalizer: new HarmonyMethod(typeof(Vehicles), nameof(SkyFinalizer)));
            Plugin.Log.LogInfo("vehicles: a Soul of Chaos world's missing sky is skipped");
        }
        var building = AccessTools.Method(typeof(Last.Entity.Field.FieldMapObjectDefault), "Last_Entity_Field_IBuildingEntity_SetupBuilding");
        if (building == null)
        {
            Plugin.Log.LogWarning("vehicles: FieldMapObjectDefault's SetupBuilding not found");
        }
        else
        {
            harmony.Patch(building, finalizer: new HarmonyMethod(typeof(Vehicles), nameof(BuildingFinalizer)));
            harmony.Patch(
                AccessTools.Method(typeof(BirdViewController), "BuildingSetup"),
                postfix: new HarmonyMethod(typeof(Vehicles), nameof(BuildingSetupPostfix)));
        }
        string path = Path.Combine(modFolder, DataFile);
        if (!File.Exists(path) || !Load(File.ReadAllText(path)))
        {
            Plugin.Log.LogWarning("vehicles: no small worlds in visits.json: no ship on them");
            return;
        }
        // each its own code in GameAssembly.dll (rva 7b6980, 879b40, e42090, 87abd0: one method each)
        harmony.Patch(
            AccessTools.Method(typeof(FieldController), "TransportationDownloadData"),
            prefix: new HarmonyMethod(typeof(Vehicles), nameof(DownloadPrefix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(UserDataManager), nameof(UserDataManager.GetOwnedTransportationsClone)),
            postfix: new HarmonyMethod(typeof(Vehicles), nameof(ClonePostfix))
        );
        harmony.Patch(
            AccessTools.PropertyGetter(typeof(OwnedTransportationData), nameof(OwnedTransportationData.Enable)),
            postfix: new HarmonyMethod(typeof(Vehicles), nameof(EnablePostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(UserDataManager), nameof(UserDataManager.SetTransportationData)),
            prefix: new HarmonyMethod(typeof(Vehicles), nameof(UploadPrefix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(FieldMap), nameof(FieldMap.LateUpdate)),
            postfix: new HarmonyMethod(typeof(Vehicles), nameof(DismountTick))
        );
        Plugin.Log.LogInfo($"vehicles: the ship waits on {stay!.Count} small worlds, lent to FF1 PR's clone; the save's own vehicles and flags untouched");
    }

    private static bool Load(string json)
    {
        using JsonDocument doc = JsonDocument.Parse(json);
        if (!doc.RootElement.TryGetProperty("small_worlds", out JsonElement small))
        {
            return false;
        }
        JsonElement vars = small.GetProperty("vars");
        var list = new List<SmallWorld>();
        foreach (JsonElement m in small.GetProperty("maps").EnumerateArray())
        {
            JsonElement ship = m.GetProperty("ship");
            bool hasAir = m.TryGetProperty("airship", out JsonElement air);
            list.Add(new SmallWorld(
                m.GetProperty("map").GetInt32(),
                ship[0].GetInt32(), ship[1].GetInt32(),
                hasAir ? air[0].GetInt32() : null, hasAir ? air[1].GetInt32() : null,
                m.TryGetProperty("airship_flag", out JsonElement f) ? f.GetInt32() : -1));
        }
        stay = new SmallWorldStay(list, vars[0].GetInt32(), vars[1].GetInt32(), vars[2].GetInt32(),
            small.GetProperty("scene").GetInt32());
        return stay.Count > 0;
    }

    // a copy of a vanilla map in its group: "Map_10010_1_normal" -> the vanilla map's "Map_10010_normal"
    private static readonly System.Text.RegularExpressions.Regex CopyName = new(@"^(Map_\d+)_\d+(_.*)$");

    /// <summary>
    /// A Soul of Chaos map drawn in FF1 PR's world tiles (the small worlds, Map_10010_n) takes the world's
    /// own sky, fog and sky-fog pictures: without the fog the world's tile shader draws the ground white
    /// from the air (seen 2026-12-01 on 929 and 990).
    /// </summary>
    private static void SkyPrefix(ref string name)
    {
        int map = UserDataManager.Instance()?.CurrentMapId ?? -1;
        var m = CopyName.Match(name ?? "");
        if (map >= FirstSocMap && m.Success)
        {
            name = m.Groups[1].Value + m.Groups[2].Value;
        }
    }

    private static Exception? SkyFinalizer(Exception? __exception, string name)
    {
        if (__exception == null)
        {
            return null;
        }
        int map = UserDataManager.Instance()?.CurrentMapId ?? -1;
        // only the missing picture (a dictionary lookup by the map's name), not any other failure
        if (map >= FirstSocMap && __exception.Message.Contains(MissingKey, StringComparison.Ordinal))
        {
            Plugin.Log.LogInfo($"vehicles: map {map}: no sky picture '{name}' ({__exception.GetType().Name}), skipped");
            return null;
        }
        return __exception;
    }

    // the map objects whose bird's-eye set-up threw at this takeoff (native pointers)
    private static readonly HashSet<IntPtr> failedBuildings = new();

    /// <summary>
    /// The airship's takeoff sets every map object up for the bird's-eye view
    /// (BirdViewController.BuildingSetup), then moves, fogs and turns them every frame. A Soul of Chaos
    /// object FF1 PR's world never carries throws a NullReferenceException there: the takeoff stopped
    /// half done and the airship moved by the walking layer (seen 2026-12-01 on 929). Such an object is
    /// noted here and left out of the view (BuildingSetupPostfix); it stays drawn as on the ground.
    /// </summary>
    private static Exception? BuildingFinalizer(Exception? __exception, Last.Entity.Field.FieldMapObjectDefault __instance)
    {
        if (__exception == null)
        {
            return null;
        }
        int map = UserDataManager.Instance()?.CurrentMapId ?? -1;
        if (map < FirstSocMap || !__exception.Message.Contains(nameof(NullReferenceException), StringComparison.Ordinal))
        {
            return __exception;
        }
        failedBuildings.Add(__instance.Pointer);
        Plugin.Log.LogInfo($"vehicles: map {map}: '{__instance.name}' has no bird's-eye set-up; left out of the airship's view");
        return null;
    }

    private static void BuildingSetupPostfix(BirdViewController __instance)
    {
        if (failedBuildings.Count == 0)
        {
            return;
        }
        var list = __instance.buildingEntityList;
        for (int i = list.Count - 1; i >= 0; i--)
        {
            var entity = list[i]?.FieldEntity;
            if (entity != null && failedBuildings.Contains(entity.Pointer))
            {
                list.RemoveAt(i);
            }
        }
        failedBuildings.Clear();
    }

    /// <summary>Just before FF1 PR sets up the map's vehicles from the save's owned entries.</summary>
    private static void DownloadPrefix(FieldController __instance)
    {
        try
        {
            int map = UserDataManager.Instance()?.CurrentMapId ?? -1;
            DataStorage s = DataStorage.Instance;
            if (stay == null || s == null)
            {
                return;
            }
            var vars = new Vars(s);
            RepairLegacy(s, vars, map);
            SmallWorld? world = stay.World(map);
            // the vehicle the party is in now (GetPlayerId is the player's own entry, 1 even aboard: seen 2026-12-01)
            int riding = __instance.transportation?.Last_Map_ITransportation_GetCurrentTransportationId() ?? VehicleLogic.FootId;
            // the floor's flag counts only if the floor flags are this floor's: arriving from another floor
            // (the B5 boss sets the same Soul of Chaos flag 1) they are still that floor's until this map's
            // start-up script clears them, which runs after this hook
            bool airFlag = world != null && world.AirFlag >= 0 && world.Air0 != null
                && s.Get(DataStorage.Category.kScenarioFlag1, world.AirFlag) != 0
                && FloorMark(s) == map - FirstPrMap;
            StayPlan plan = stay.OnMapSetup(vars, map, riding, airFlag);
            if (plan.Dismount)
            {
                // off the vehicle once the new map is up: FF1 PR keeps the current vehicle in its
                // TransportationController across the map change (the LoadData already says on foot), and
                // ChangeTransportation during MapSetup left the map change hanging (seen 2026-12-01)
                dismountPending = true;
                Plugin.Log.LogInfo($"vehicles: map {map}: the party left a small world riding {riding}; on foot once the map is up");
            }
            if (world != null)
            {
                Plugin.Log.LogInfo($"vehicles: map {map}: the stay's ship {stay.Entry(vars, VehicleLogic.ShipId)}, airship {stay.Entry(vars, VehicleLogic.AirshipId)}");
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"vehicles: map setup: {e}");
        }
    }

    /// <summary>FF1 PR's clone of the owned list: on a small world its ship and airship are the stay's.</summary>
    private static void ClonePostfix(Il2CppSystem.Collections.Generic.List<OwnedTransportationData> __result)
    {
        try
        {
            int map = UserDataManager.Instance()?.CurrentMapId ?? -1;
            DataStorage s = DataStorage.Instance;
            if (stay == null || s == null || __result == null || !stay.IsSmallWorld(map))
            {
                return;
            }
            var vars = new Vars(s);
            for (int i = 0; i < __result.Count; i++)
            {
                var e = __result[i];
                if (e != null && stay.Lend(vars, map, e.Id) is VehicleEntry v)
                {
                    e.MapId = v.MapId;
                    e.Position = new Vector3(v.X, v.Y, v.LayerZ);
                    e.Direction = v.Direction;
                }
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"vehicles: clone: {e}");
        }
    }

    /// <summary>A lent vehicle (one standing on a small world) is owned, without its release flag.</summary>
    private static void EnablePostfix(OwnedTransportationData __instance, ref bool __result)
    {
        if (!__result && stay != null && __instance != null && stay.OwnedForStay(__instance.MapId, __instance.Id))
        {
            __result = true;
        }
    }

    /// <summary>FF1 PR writes a moved vehicle back: one standing on a small world goes to the stay instead.</summary>
    private static bool UploadPrefix(OwnedTransportationData data, ref bool __result)
    {
        try
        {
            DataStorage s = DataStorage.Instance;
            if (stay == null || s == null || data == null || !stay.Divert(new Vars(s), data.Id, Entry(data, false)))
            {
                return true;
            }
            __result = true;
            return false;
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"vehicles: upload: {e}");
            return true;
        }
    }

    /// <summary>A save made before S4 on a small world: the player's own vehicles and release flags put back (the
    /// one place this plugin writes FF1 PR's own state: ModStorage.RepairBase).</summary>
    private static void RepairLegacy(DataStorage s, Vars vars, int map)
    {
        var list = UserDataManager.Instance()?._OwnedTransportationList_k__BackingField;
        OwnedTransportationData? ship = null, airship = null;
        for (int i = 0; list != null && i < list.Count; i++)
        {
            var e = list[i];
            if (e?.Id == VehicleLogic.ShipId) ship = e;
            else if (e?.Id == VehicleLogic.AirshipId) airship = e;
        }
        if (ship == null || airship == null)
        {
            return;
        }
        var own = stay!.Legacy(vars, map, Entry(ship, false), Entry(airship, false));
        if (own == null)
        {
            return;
        }
        Repair(s, ship, own.Value.Ship, VehicleLogic.ShipId);
        Repair(s, airship, own.Value.Airship, VehicleLogic.AirshipId);
        Plugin.Log.LogInfo($"vehicles: map {map}: a save from before S4: the player's own ship ({own.Value.Ship}) and airship ({own.Value.Airship}) put back");
    }

    /// <summary>The vehicle's release flag (transportation.csv), which makes it owned.</summary>
    private static int ReleaseFlag(int id) =>
        Last.Data.Master.MasterManager.Instance?.GetData<Last.Data.Master.Transportation>(id)?.ReleaseFlag ?? -1;

    private static VehicleEntry Entry(OwnedTransportationData e, bool owned)
    {
        Vector3 p = e.Position;
        return new VehicleEntry(e.MapId, (int)Math.Round(p.x), (int)Math.Round(p.y), (int)Math.Round(p.z), e.Direction, owned);
    }

    private static void Repair(DataStorage s, OwnedTransportationData e, VehicleEntry v, int id)
    {
        e.MapId = v.MapId;
        e.Position = new Vector3(v.X, v.Y, v.LayerZ);
        e.Direction = v.Direction;
        int flag = ReleaseFlag(id);
        if (flag >= 0)
        {
            ModStorage.RepairBase(s, DataStorage.Category.kTreasureFlag1, flag, v.Owned ? 1 : 0, "a small-world stay saved before S4");
        }
    }
}
