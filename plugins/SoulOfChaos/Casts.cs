using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.CompilerServices;
using System.Text.Json;
using HarmonyLib;
using Il2CppInterop.Runtime;
using Last.Battle;
using Last.Data.Master;
using Last.Data.User;
using Last.Management;

namespace SoulOfChaos;

/// <summary>
/// Dawn of Souls' items that cast a spell in battle (the Fangs, the Curtains...). FF1 PR gives a used item its
/// spell only when it is a weapon or armour (<c>FunctionUtility.GetItemFunction</c>, rva e0a570 in 1.2.1.0); a
/// plain item gets none, and the damage routine (<c>CalcControllerProvider.GetMagicStatus</c>) reads it all the
/// same, so the battle stopped for good. Here such an item is given its spell the way the game
/// gives a weapon its own: items.json's <c>casts</c>, item to ability, from scripts/soc_items.py.
/// Where that does not work (another version of the game) the three Fangs cannot be used in battle:
/// <see cref="Work"/> asks before the game reads its item table.
/// </summary>
internal static class Casts
{
    internal const string Name = "casts";
    private const string Refused =
        "casts: this version of the game does not take an item's spell from the mod, so the Red, White and Blue Fang cannot be used in battle";

    private static readonly Dictionary<int, int> spells = new();
    private static bool asking, answered;
    private static bool? works;

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, "items.json");
        if (!File.Exists(path))
        {
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            if (doc.RootElement.TryGetProperty("casts", out JsonElement casts))
            {
                foreach (JsonProperty c in casts.EnumerateObject())
                {
                    spells[int.Parse(c.Name)] = c.Value.GetInt32();
                }
            }
        }
        if (spells.Count == 0)
        {
            return;
        }
        harmony.Patch(
            AccessTools.Method(typeof(FunctionUtility), nameof(FunctionUtility.GetItemFunction)),
            prefix: new HarmonyMethod(typeof(Casts), nameof(ItemPrefix))
        );
        Plugin.Log.LogInfo($"casts: {spells.Count} items cast their spell in battle");
    }

    /// <summary>
    /// Whether the game comes by the hook on its own way to a used item's effect. A hook that went in proves nothing: the
    /// game may have been built with the hooked method copied into its caller. So the caller is run once, with an item
    /// that is none, and the hook has to answer. If not, the player's log says so.
    /// </summary>
    internal static bool Work() => works ??= Answers();

    private static bool Answers()
    {
        string why = "";
        answered = false;
        asking = true;
        try
        {
            Ask();
        }
        catch (Exception e)
        {
            answered = false;
            why = $" ({e.GetType().Name})";
        }
        finally
        {
            asking = false;
        }
        if (answered)
        {
            Plugin.Log.LogInfo("casts: the game asks the mod for an item's spell");
        }
        else
        {
            Report.NotWorking(Name, Refused + why);
        }
        return answered;
    }

    // apart, so that a version of the game without one of these fails inside Work's try
    [MethodImpl(MethodImplOptions.NoInlining)]
    private static void Ask()
    {
        var items = new Il2CppSystem.Collections.Generic.List<OwnedItemData>();
        items.Add(null!);
        // without its constructor, which is made for a real act
        var act = new BattleActData(IL2CPP.il2cpp_object_new(Il2CppClassPointerStore<BattleActData>.NativeClassPtr));
        act.abilityList = new Il2CppSystem.Collections.Generic.List<Ability>();
        act.itemList = items;
        _ = new FunctionGroupInfo(act);
    }

    private static bool ItemPrefix(BattleActData battleActData, ref Il2CppSystem.Collections.Generic.List<BattleBaseFunction> __result)
    {
        if (asking)
        {
            __result = new Il2CppSystem.Collections.Generic.List<BattleBaseFunction>();
            answered = true;
            return false;
        }
        GiveSpell(battleActData);
        return true;
    }

    // when this fails there is no way round: an item with no effect at all stops the battle too
    // (FunctionGroupInfo.HitCalc). The spells are the game's own, and the build takes them from its table.
    private static void GiveSpell(BattleActData battleActData)
    {
        try
        {
            var items = battleActData?.itemList;
            if (items == null || items.Count == 0 || !spells.TryGetValue(items[0].ContentId, out int id))
            {
                return;
            }
            Ability? spell = MasterManager.Instance?.GetData<Ability>(id);
            if (spell == null)
            {
                Plugin.Log.LogError($"casts: item {items[0].ContentId} casts ability {id}, which the game does not have");
                return;
            }
            var list = new Il2CppSystem.Collections.Generic.List<Ability>();
            list.Add(spell);
            battleActData!.abilityList = list;
            Plugin.Log.LogInfo($"casts: item {items[0].ContentId} casts ability {id}");
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"casts: {e}");
        }
    }
}
