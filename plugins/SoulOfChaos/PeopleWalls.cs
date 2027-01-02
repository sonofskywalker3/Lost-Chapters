using System;
using HarmonyLib;
using Last.Entity.Field;
using Last.Map;
using SoulOfChaos.Core;

namespace SoulOfChaos;

/// <summary>
/// People on a small world have the walls of one on foot, whatever the party rides, as in Dawn of Souls (ROM 0x08057CE8).
/// On a world FF1 PR has one set of walls for each vehicle and keeps up only those of the one the party is in, for
/// everybody (TransportationController.CollisionEnable): while it flew, a person walked over mountains and sea, and
/// while it sailed, no ground was open to them and they stood still.
/// The walking ones go up when the game looks where a person can go or be pushed, and those it had put up come back
/// once the step has begun: the move itself (FieldEntity.MoveTo) asks the walls a second time. These people go one cell
/// at a time (move_step 1); the later cells of a longer way would be asked about after that.
/// A person the party flies exactly above walks on too. FF1 PR feels for a way from the person's own cell, meets the
/// party there and finds none (FieldCharaEntity.CanEnter); Dawn of Souls asks only about the cell stepped onto, and that
/// one stays shut while the party is over it. Not while the ship still moves: the original shuts the cell it leaves too.
/// A class of its own: a patch's state is shared by all the patches of its class on one method.
/// </summary>
internal static class PeopleWalls
{
    private static int up; // the walls the game itself put up last
    private static bool ours; // the call comes from here
    private static TransportationController? changed; // whose walls are to be put back

    internal static void Install(Harmony harmony)
    {
        harmony.Patch(
            AccessTools.Method(typeof(TransportationController), nameof(TransportationController.CollisionEnable)),
            prefix: new HarmonyMethod(typeof(PeopleWalls), nameof(EnablePrefix))
        );
        // a wandering person's turn: now and then it looks for a step (the walls go up), and then takes it
        harmony.Patch(
            AccessTools.Method(typeof(FieldNonPlayerAreaMoveController), nameof(FieldNonPlayerAreaMoveController.SearchDestPositionListInRange)),
            prefix: new HarmonyMethod(typeof(PeopleWalls), nameof(AskPrefix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(FieldNonPlayerAreaMoveController), nameof(FieldNonPlayerAreaMoveController.UpdateController)),
            finalizer: new HarmonyMethod(typeof(PeopleWalls), nameof(AskFinalizer))
        );
        harmony.Patch(
            AccessTools.Method(typeof(FieldNonPlayerController), nameof(FieldNonPlayerController.HitPlayer)),
            prefix: new HarmonyMethod(typeof(PeopleWalls), nameof(AskPrefix)),
            finalizer: new HarmonyMethod(typeof(PeopleWalls), nameof(AskFinalizer))
        );
        harmony.Patch(
            AccessTools.Method(typeof(FieldCharaEntity), nameof(FieldCharaEntity.CanEnter)),
            postfix: new HarmonyMethod(typeof(PeopleWalls), nameof(EnterPostfix))
        );
    }

    private static void EnablePrefix(int changeTransportationId)
    {
        if (!ours)
        {
            up = changeTransportationId;
        }
    }

    private static void AskPrefix(FieldNonPlayerController __instance)
    {
        try
        {
            if (changed == null && up > 0 && up != VehicleLogic.FootId && Walkers.OnSmallWorld(__instance, out TransportationController? vehicles))
            {
                changed = vehicles;
                PutUp(vehicles!, VehicleLogic.FootId);
            }
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"people's walls: {ex}");
        }
    }

    /// <summary>A finalizer, so that it runs also when the game's own code throws.</summary>
    private static void AskFinalizer()
    {
        TransportationController? vehicles = changed;
        changed = null;
        if (vehicles == null)
        {
            return;
        }
        try
        {
            PutUp(vehicles, up);
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"people's walls: back: {ex}");
        }
    }

    /// <summary>May <paramref name="enterEntity"/> go through this one? A person may leave the cell the party is above.</summary>
    private static void EnterPostfix(FieldCharaEntity __instance, FieldEntity enterEntity, ref bool __result)
    {
        try
        {
            if (!__result && up == VehicleLogic.AirshipId && enterEntity?.TryCast<FieldNonPlayer>() is { } npc && __instance.TryCast<FieldPlayer>() is { } party)
            {
                __result = !party.IsMoving && Walkers.IsAbove(party, npc);
            }
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"people's walls: under the party: {ex}");
        }
    }

    private static void PutUp(TransportationController vehicles, int id)
    {
        ours = true;
        try
        {
            vehicles.CollisionEnable(id);
        }
        finally
        {
            ours = false;
        }
    }
}
