using System;
using System.Collections.Generic;
using HarmonyLib;
using Last.Entity.Field;
using Last.Management;
using Last.Map;
using Last.Map.Renderer;
using UnityEngine;

namespace SoulOfChaos;

/// <summary>
/// A door an event opens while the party is there (Seahold 0x96's three, the dragon trial 0xA4's
/// lock) is an invisible NPC named <see cref="LockName"/>, one on each walking layer, because FF1
/// PR's events can hide an NPC but not its locked-door object. On a room door its cell also holds
/// the door's layer switch into the room, and FF1 PR 1.2.1.0 moves anything standing there to the
/// room's layer: both copies ended on the bottom layer (seen with the harness's <c>interact</c>:
/// both at Unity layer 9, the party outside at 11), and the field only offers a talk target on the
/// party's own layer, so talking to the door said nothing. This keeps each copy on the layer the
/// map put it on, so the copy on the party's side answers with the door's line, as Dawn of Souls'
/// does. Nothing else changes layer differently.
///
/// A locked door also stays shut. FF1 PR opens a door when the party pushes at its open trigger
/// and does not look for a lock on the same cell; its own locked doors have no trigger. So while a lock
/// stands on the trigger's cell (<see cref="LockName"/>, or one of the builder's other blockers: a beaten
/// boss's sealed room, 0xAC's barred door) the push opens nothing. FF1 PR marks the trigger as used only
/// inside the call this skips, so the door opens as usual once the lock is gone.
///
/// A door that is open when its lock comes up is shut: the party walks into a boss's room, beats him,
/// and Dawn of Souls shows the barred door behind it shut, where FF1 PR leaves a room door open until the map
/// is built again. FF1 PR puts an event's objects on the map through <c>FieldController.EntitiesSetup</c>.
/// </summary>
internal static class Doors
{
    /// <summary>The builder's name for the lock NPCs (scripts/soc_dungeon.py, add_things).</summary>
    internal const string LockName = "SocClearLock";

    /// <summary>The builder's name for its other blockers, before their number (scripts/soc_events.py, blocker).</summary>
    internal const string BlockerPrefix = "SocLock";
    private const int LogMax = 20;
    private static int kept;
    private static int shut;
    private static int closed;

    internal static void Install(Harmony harmony)
    {
        harmony.Patch(
            AccessTools.Method(typeof(SwitchLayerEventEntity), nameof(SwitchLayerEventEntity.ChangeLayer)),
            prefix: new HarmonyMethod(typeof(Doors), nameof(SwitchPrefix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(EventProcedure), nameof(EventProcedure.EventOpenTrigger)),
            prefix: new HarmonyMethod(typeof(Doors), nameof(OpenPrefix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(FieldController), nameof(FieldController.EntitiesSetup)),
            postfix: new HarmonyMethod(typeof(Doors), nameof(SetupPostfix))
        );
        Plugin.Log.LogInfo("doors: the lock NPCs keep their own walking layer; a locked door stays shut");
    }

    private static bool IsLock(FieldEntity? entity) => entity?.Property?.Name == LockName;

    private static bool SwitchPrefix(GameObject targetObject) =>
        Keep(targetObject == null ? null : targetObject.GetComponent<FieldEntity>(), "switch");

    private static bool Keep(FieldEntity? entity, string where)
    {
        if (!IsLock(entity))
        {
            return true;
        }
        if (++kept <= LogMax)
        {
            Plugin.Log.LogInfo($"doors: lock {entity!.Property.EntityId} kept on its layer ({where})");
        }
        return false;
    }

    private static bool OpenPrefix(FieldOpenTriggerEntity hitOpenTriggerEntity)
    {
        try
        {
            FieldEntity? held = LockOn(hitOpenTriggerEntity);
            if (held == null)
            {
                return true;
            }
            if (++shut <= LogMax)
            {
                PropertyEntity p = held.Property;
                Plugin.Log.LogInfo(
                    $"doors: the door at ({p.TilePosition.x},{p.TilePosition.y}) stays shut, {p.Name} {p.EntityId} stands on it"
                );
            }
            return false;
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"doors: {ex}");
            return true;
        }
    }

    private static void SetupPostfix()
    {
        try
        {
            CloseLocked();
        }
        catch (Exception ex)
        {
            Plugin.Log.LogError($"doors: {ex}");
        }
    }

    /// <summary>Every opened door with a lock on it back to its first picture, its trigger unused again.</summary>
    private static void CloseLocked()
    {
        Il2CppSystem.Collections.Generic.List<Entities>? all = EntityManager.Instance?.registerEntityList;
        if (all == null)
        {
            return;
        }
        var opened = new List<FieldOpenTriggerEntity>();
        foreach (Entities one in all)
        {
            FieldOpenTriggerEntity? trigger = one == null ? null : one.TryCast<FieldOpenTriggerEntity>();
            if (trigger != null && trigger.IsAlreadyHit && LockOn(trigger) != null)
            {
                opened.Add(trigger);
            }
        }
        if (opened.Count == 0)
        {
            return;
        }
        var doors = new HashSet<int>();
        foreach (FieldOpenTriggerEntity trigger in opened)
        {
            PropertyEvent? link = trigger.Property.TryCast<PropertyEvent>();
            if (link != null)
            {
                doors.Add(link.LinkObjectId);
            }
            trigger.Reset();
        }
        foreach (Entities one in all)
        {
            FieldTileAnimRegionEntity? door = one == null ? null : one.TryCast<FieldTileAnimRegionEntity>();
            if (door?.Property == null || door.animationUVDatas == null || !doors.Contains(door.Property.ObjectId))
            {
                continue;
            }
            door.Reset();
            foreach (MapTileUVData cell in door.animationUVDatas)
            {
                cell?.Reset();
            }
        }
        foreach (BaseMapRenderer renderer in UnityEngine.Object.FindObjectsOfType<BaseMapRenderer>())
        {
            renderer.ReflectUvDatas();
        }
        if (++closed <= LogMax)
        {
            Plugin.Log.LogInfo($"doors: {doors.Count} open doors are shut, a lock stands on them now");
        }
    }

    /// <summary>The lock on this trigger's cell; one that an event or a flag has removed is switched off.</summary>
    private static FieldEntity? LockOn(FieldEntity? trigger)
    {
        Il2CppSystem.Collections.Generic.List<Entities>? all = EntityManager.Instance?.registerEntityList;
        if (trigger?.Property == null || all == null)
        {
            return null;
        }
        Vector2 cell = trigger.Property.TilePosition;
        foreach (Entities one in all)
        {
            FieldEntity? e = one == null ? null : one.TryCast<FieldEntity>();
            string? name = e?.Property?.Name;
            if (
                name != null
                && (name == LockName || name.StartsWith(BlockerPrefix, StringComparison.Ordinal))
                && e!.gameObject.activeInHierarchy
                && e.Property.TilePosition == cell
            )
            {
                return e;
            }
        }
        return null;
    }
}
