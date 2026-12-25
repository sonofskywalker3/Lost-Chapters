using System.Collections.Generic;
using System.Linq;
using HarmonyLib;
using Last.Data.Master;
using Last.Data.User;
using Last.Management;
using Last.Systems;

namespace SoulOfChaos;

/// <summary>
/// Exit, Teleport and Emergency Exit cannot be used on a Soul of Chaos floor, as on Dawn of Souls
/// (its field menu greys them past map 0x7B; the entrances allow them). The builder marks the
/// floors with moving_availability 0 in their map rows; FF1 PR 1.2.1.0 does not check that column
/// when an item casts Exit (seen: the mod's Emergency Exit ran on such a floor), so this does:
/// on a map whose row has 0 there, a menu spell or item whose menu function is Exit's or
/// Teleport's is not usable. Nothing changes on a map whose row allows moving.
/// </summary>
internal static class FieldMenu
{
    // ability.csv: 42 Teleport, 47 Exit (FF1 PR 1.2.1.0)
    private static readonly int[] MovingAbilities = { 42, 47 };
    private const int MovingBlocked = 0;
    private static HashSet<int>? movingFunctions;

    internal static void Install(Harmony harmony)
    {
        var spellPostfix = new HarmonyMethod(typeof(FieldMenu), nameof(SpellPostfix));
        int n = 0;
        foreach (var m in typeof(AbilityUtility).GetMethods().Where(m => m.Name == nameof(AbilityUtility.CanUseMenuAbility)))
        {
            harmony.Patch(m, postfix: spellPostfix);
            n++;
        }
        harmony.Patch(
            AccessTools.Method(typeof(OwnedItemClient), nameof(OwnedItemClient.IsUseNonTargetFunction)),
            postfix: new HarmonyMethod(typeof(FieldMenu), nameof(ItemPostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(OwnedItemClient), nameof(OwnedItemClient.IsUseFunction)),
            postfix: new HarmonyMethod(typeof(FieldMenu), nameof(ItemByContentPostfix))
        );
        Plugin.Log.LogInfo($"field menu: Exit, Teleport and their items blocked where a map row forbids moving ({n} spell checks hooked)");
    }

    /// <summary>Exit's and Teleport's menu function groups, read from the game's own rows.</summary>
    private static HashSet<int> MovingFunctions()
    {
        if (movingFunctions == null || movingFunctions.Count == 0)
        {
            var found = new HashSet<int>();
            foreach (int id in MovingAbilities)
            {
                Ability? a = MasterManager.Instance?.GetData<Ability>(id);
                if (a != null && a.MenuFunctionGroupId > 0)
                {
                    found.Add(a.MenuFunctionGroupId);
                }
            }
            movingFunctions = found;
        }
        return movingFunctions;
    }

    private static bool MovingForbiddenHere()
    {
        int mapId = UserDataManager.Instance()?.CurrentMapId ?? -1;
        Map? row = mapId > 0 ? MasterManager.Instance?.GetData<Map>(mapId) : null;
        return row != null && row.MovingAvailability == MovingBlocked;
    }

    private static void SpellPostfix(object[] __args, ref bool __result)
    {
        if (!__result || !MovingForbiddenHere())
        {
            return;
        }
        foreach (object arg in __args)
        {
            Ability? ability = arg switch
            {
                OwnedAbility owned => owned.Ability,
                Ability a => a,
                _ => null,
            };
            if (ability != null && MovingFunctions().Contains(ability.MenuFunctionGroupId))
            {
                __result = false;
                return;
            }
        }
    }

    private static void ItemPostfix(OwnedItemData data, ref bool __result)
    {
        if (__result && data != null && MovingForbiddenHere() && MovingFunctions().Contains(data.MenuFunctionGroupId))
        {
            __result = false;
        }
    }

    private static void ItemByContentPostfix(int contentId, ref bool __result)
    {
        if (!__result || !MovingForbiddenHere())
        {
            return;
        }
        Content? content = MasterManager.Instance?.GetData<Content>(contentId);
        Item? item = content != null && content.TypeId == (int)Last.Defaine.Content.ContentType.Item
            ? MasterManager.Instance?.GetData<Item>(content.TypeValue)
            : null;
        if (item != null && MovingFunctions().Contains(item.MenuFunctionGroupId))
        {
            __result = false;
        }
    }
}
