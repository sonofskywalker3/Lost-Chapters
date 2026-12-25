using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using HarmonyLib;
using Last.Data.Master;
using Last.Entity.Field;
using Last.Management;
using Last.Map;
using SoulOfChaos.Core;
using UnityEngine;

namespace SoulOfChaos;

/// <summary>
/// Dawn of Souls' canoe floors: on Whisperwind's entrance 0x7B (PR 903), on 0xAE (PR 954) and
/// everywhere on Lifespring's 0xA1 (PR 941) the original draws the party in the canoe on the listed cells
/// (<see cref="CanoeFloor.InCanoe"/>; scripts/soc_cells.py CANOE_FLOORS). Data: visits.json "canoe_floors".
/// Only the party's picture changes, as in the original: FF1 PR's canoe picture, which the game loads with every
/// map, is put on the party's sprite by FieldSpriteEntity.SetAssetStructure, the call FF1 PR changes the leader's
/// picture with. The party goes on walking for the game: doors, talk and encounters are untouched. It cannot dash
/// in the canoe: FF1 PR's own canoe cannot (its dash key does nothing on a world map, the only place its
/// canoe goes: FieldPlayerKeyController asks IMapAccessor.CheckCurrentWorldMap), nor can Dawn of Souls' (0x08056472).
/// While an event runs, FF1 PR hides the party and draws its stand-in, the leader's puppet, at the same place
/// (Integrator.InitializePlayerPuppetEntities): it gets the same picture by the same rule.
/// (FieldPlayer.GetOn is not called: it changes no picture, but sets the ship's speed and brings up the
/// "Disembark" prompt.)
/// </summary>
internal static class CanoeFloors
{
    private const string DataFile = "visits.json";
    private const int CanoeId = 2; // transportation.csv: the canoe
    private const int LogLimit = 40;
    private static readonly Dictionary<int, CanoeFloor> floors = new();
    private static int logs;
    private static bool failed;
    private static (Vector3 From, Vector3 To)? slowed; // the step already stretched
    private static bool puppetInCanoe; // left on the event's figure: put right on the next map too

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, DataFile);
        if (!File.Exists(path))
        {
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            if (!doc.RootElement.TryGetProperty("canoe_floors", out JsonElement data))
            {
                Plugin.Log.LogWarning("canoe floors: none in visits.json");
                return;
            }
            foreach (JsonProperty m in data.EnumerateObject())
            {
                floors[int.Parse(m.Name)] = new CanoeFloor(
                    m.Value.GetProperty("width").GetInt32(), m.Value.GetProperty("cells").GetString() ?? "");
            }
        }
        harmony.Patch(
            AccessTools.Method(typeof(FieldMap), nameof(FieldMap.LateUpdate)),
            postfix: new HarmonyMethod(typeof(CanoeFloors), nameof(Tick)));
        harmony.Patch(
            AccessTools.Method(typeof(FieldController), nameof(FieldController.SetupCurrentInvalidContent)),
            postfix: new HarmonyMethod(typeof(CanoeFloors), nameof(NoTentsAfloat)));
        Plugin.Log.LogInfo($"canoe floors: the party drawn in the canoe on {floors.Count} maps ({string.Join(", ", floors.Keys)})");
    }

    private static void Tick(FieldMap __instance)
    {
        if (Loading.Now)
        {
            return; // the event's figure is found by the party's order, a list then being refilled
        }
        try
        {
            FieldController? controller = __instance?.fieldController;
            FieldPlayer? player = controller?.player;
            // the map really loaded: the save's map id is still the last floor's while a file loads
            MapModel? model = controller?.mapManager?.CurrentMapModel;
            if (controller == null || player == null || model?.Attribute == null)
            {
                return;
            }
            if (!floors.TryGetValue(model.mapId, out CanoeFloor? floor) && !puppetInCanoe)
            {
                return;
            }
            TransportationController? vehicles = controller.transportation;
            FieldEntityAssetStructure? walking = vehicles?.playerTransport?.Structure;
            FieldEntityAssetStructure? canoe = vehicles?.infoData?.GetInfoDataAllSearches(CanoeId)?.Structure;
            if (vehicles == null || walking == null || canoe == null
                || vehicles.Last_Map_ITransportation_GetCurrentTransportationId() != VehicleLogic.FootId)
            {
                return; // still being set up, or FF1 PR's own vehicle
            }
            bool party = InCanoe(controller, floor, player);
            if (floor != null && Draw(player, party, walking, canoe))
            {
                player.loopAnim = player.spriteAnimLastField?.PlayingMode == AnimationPlayMode.Loop; // as FF1 PR's GetOn sets it
                Log("the party", party);
            }
            Slow(player, party);
            FieldSpriteEntity? puppet = controller.GetPlayerPuppetEntity()?.TryCast<FieldSpriteEntity>();
            if (puppet == null)
            {
                return;
            }
            // hidden (no event runs) it stands where the last event left it: it is kept as the party is
            puppetInCanoe = puppet.gameObject.activeInHierarchy ? InCanoe(controller, floor, puppet) : party;
            if (Draw(puppet, puppetInCanoe, walking, canoe))
            {
                Log("the event's figure", puppetInCanoe);
            }

            void Log(string who, bool inCanoe)
            {
                if (logs++ < LogLimit)
                {
                    (int x, int y) = Cell(controller, player.transform.localPosition);
                    Plugin.Log.LogInfo($"canoe floors: map {model.mapId}, the party at {x},{y}: {who} {(inCanoe ? "in the canoe" : "on foot")}");
                }
            }
        }
        catch (Exception e)
        {
            if (!failed)
            {
                Plugin.Log.LogError($"canoe floors: {e}");
            }
            failed = true; // once: this runs every frame
        }
    }

    private static bool InCanoe(FieldController controller, CanoeFloor? floor, FieldEntity who)
    {
        Vector3 here = who.transform.localPosition; // as startPos and destPos are
        return floor != null && floor.InCanoe(
            Cell(controller, who.IsMoving ? who.startPos : here), Cell(controller, who.IsMoving ? who.destPos : here));
    }

    /// <summary>
    /// No Sleeping Bag, Tent or Cottage in the canoe, as FF1 PR refuses them in each of its vehicles
    /// on the world map, where Save works all the same. When the menu opens, the game picks its list of what cannot
    /// be used by the vehicle it knows of; on these floors the party only looks to be in one, so the game's own
    /// sleeping items are added here, to a copy (the game keeps its lists). The rest of its vehicle list, the Exit
    /// and Teleport spells, is left out: they work at an entrance as on Dawn of Souls (0x080304A6).
    /// </summary>
    private static void NoTentsAfloat(FieldController __instance)
    {
        try
        {
            MapModel? model = __instance.mapManager?.CurrentMapModel;
            FieldPlayer? player = __instance.player;
            var tents = __instance.contentInvalid?.sleepingConstantsList;
            UserDataManager? data = UserDataManager.Instance();
            if (model == null || player == null || tents == null || data?.CurrentlyInvalidContentIds == null
                || !floors.TryGetValue(model.mapId, out CanoeFloor? floor) || !InCanoe(__instance, floor, player))
            {
                return;
            }
            var refused = new Il2CppSystem.Collections.Generic.List<int>();
            foreach (int id in data.CurrentlyInvalidContentIds)
            {
                refused.Add(id);
            }
            foreach (GameConstantInt tent in tents)
            {
                refused.Add(tent.Value1);
            }
            data.CurrentlyInvalidContentIds = refused;
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"canoe floors: tents: {e}");
        }
    }

    /// <summary>
    /// A step in the canoe takes as long as a walked one, whatever the dash key and the auto-dash setting say.
    /// FF1 PR sets a step's length once, as it begins, by the pace the keys, the mouse or a route left; here it is
    /// stretched in the same frame, once a step, the time already gone with it (the party stays where it is). The
    /// pace itself is left alone: a route's next step, off the water, reads it again.
    /// </summary>
    private static void Slow(FieldPlayer player, bool inCanoe)
    {
        float pace = player.entityMoveMagnification;
        if (!inCanoe || !player.IsMoving || pace <= CanoePace.Walk)
        {
            slowed = null;
            return;
        }
        (Vector3, Vector3) step = (player.startPos, player.destPos);
        if (slowed == step)
        {
            return;
        }
        slowed = step;
        player.moveTime = CanoePace.StepTime(player.moveTime, pace);
        player.moveTimer = CanoePace.StepTime(player.moveTimer, pace);
    }

    /// <summary>Changes a figure's picture; false when it has it already, or has one an event gave it.</summary>
    private static bool Draw(FieldSpriteEntity who, bool inCanoe, FieldEntityAssetStructure walking, FieldEntityAssetStructure canoe)
    {
        (FieldEntityAssetStructure want, FieldEntityAssetStructure other) = inCanoe ? (canoe, walking) : (walking, canoe);
        if (who.AssetStructure == null || who.AssetStructure.AssetId != other.AssetId)
        {
            return false;
        }
        who.SetAssetStructure(want);
        return true;
    }

    private static (int X, int Y) Cell(FieldController controller, Vector3 at)
    {
        Vector3 cell = controller.ConvertWorldPositionToCellPosition(at);
        return ((int)Math.Round(cell.x), (int)Math.Round(cell.y));
    }
}
