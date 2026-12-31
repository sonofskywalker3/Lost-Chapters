using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using HarmonyLib;
using Last.Data;
using Last.Data.User;
using Last.Defaine.Master;
using Last.Interpreter;
using Last.Management;
using Last.Map;
using SoulOfChaos.Core;

namespace SoulOfChaos;

/// <summary>
/// Dawn of Souls' stat raisers (the apples, Soma Drop, the Plus items): FF1 PR's items cannot raise
/// a stat for good, so the builder gives them the Potion's menu row (one ally, from the menu) and
/// here their use raises the stat instead (data: items.json from scripts/soc_items.py).
/// </summary>
internal static class Items
{
    private sealed record Raiser(string Stat, int Amount, bool Plus);

    private static readonly Dictionary<int, Raiser> raisers = new();
    // "the party holds event item n" flag -> its content id, kept equal to the bag (HeldTick)
    private static readonly Dictionary<int, int> held = new();
    private const int HeldTickFrames = 10;
    private static readonly Random random = new();
    private const int SpellLevels = 8;

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, "items.json");
        if (!File.Exists(path))
        {
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            foreach (JsonProperty r in doc.RootElement.GetProperty("raisers").EnumerateObject())
            {
                JsonElement amount = r.Value.GetProperty("amount");
                bool plus = amount.ValueKind == JsonValueKind.String;
                raisers[int.Parse(r.Name)] = new Raiser(r.Value.GetProperty("stat").GetString() ?? "", plus ? 0 : amount.GetInt32(), plus);
            }
            if (doc.RootElement.TryGetProperty("held", out JsonElement h))
            {
                foreach (JsonProperty f in h.EnumerateObject())
                {
                    held[int.Parse(f.Name)] = f.Value.GetInt32();
                }
            }
        }
        string visits = Path.Combine(modFolder, "visits.json");
        if (File.Exists(visits))
        {
            using JsonDocument v = JsonDocument.Parse(File.ReadAllText(visits));
            if (v.RootElement.TryGetProperty("drains", out JsonElement d))
            {
                hpTo1Flag = d.GetProperty("hp_to_1").GetInt32();
                mpTo0Flag = d.GetProperty("mp_to_0").GetInt32();
                harmony.Patch(
                    AccessTools.Method(typeof(FieldMap), nameof(FieldMap.LateUpdate)),
                    postfix: new HarmonyMethod(typeof(Items), nameof(DrainTick))
                );
            }
        }
        if (held.Count > 0)
        {
            harmony.Patch(
                AccessTools.Method(typeof(FieldMap), nameof(FieldMap.LateUpdate)),
                postfix: new HarmonyMethod(typeof(Items), nameof(HeldTick))
            );
        }
        harmony.Patch(
            AccessTools.Method(typeof(OwnedItemClient), nameof(OwnedItemClient.IsUseFunction)),
            postfix: new HarmonyMethod(typeof(Items), nameof(CanUsePostfix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(OwnedItemClient), nameof(OwnedItemClient.UseFunction), new[] { typeof(int), typeof(Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppStructArray<int>) }),
            prefix: new HarmonyMethod(typeof(Items), nameof(UsePrefix))
        );
        harmony.Patch(
            AccessTools.Method(typeof(PlayerCharacterParameter), nameof(PlayerCharacterParameter.ConfirmedMaxMpCount)),
            postfix: new HarmonyMethod(typeof(Items), nameof(SomaPostfix)) { priority = Priority.First } // before Gear's Mitre
        );
        Plugin.Log.LogInfo($"items: {raisers.Count} stat raisers, {held.Count} event items followed in the bag");
    }

    /// <summary>On a Soul of Chaos map, each "the party holds event item n" flag follows the bag: Dawn of
    /// Souls' check_item looks in the bag (a Star Ruby kept from the main game counts for the giant), and
    /// FF1 PR's scripts can only branch on a flag.</summary>
    private static void HeldTick()
    {
        if (Loading.Now || UnityEngine.Time.frameCount % HeldTickFrames != 0 || DataStorage.Instance == null)
        {
            return;
        }
        try
        {
            UserDataManager? user = UserDataManager.Instance();
            if (user == null || Visits.DungeonOf(user.CurrentMapId) < 0)
            {
                return;
            }
            // key items (the event items are) sit in their own list; the rest in the bag. The lists, not
            // UserDataManager.SearchOwnedItem: a Steam version of the game has no such method
            var owned = new HashSet<int>();
            foreach (var list in new[] { user.GetImportantOwnedItemsClone(), user.GetOwnedItemsClone() })
            {
                if (list == null)
                {
                    return; // no save is loaded yet
                }
                foreach (OwnedItemData k in list)
                {
                    if (k.Count > 0)
                    {
                        owned.Add(k.ContentId);
                    }
                }
            }
            foreach (var (flag, content) in held)
            {
                int has = owned.Contains(content) ? 1 : 0;
                if (DataStorage.Instance.Get(DataStorage.Category.kScenarioFlag1, flag) != has)
                {
                    ModStorage.Set(DataStorage.Instance, DataStorage.Category.kScenarioFlag1, flag, has);
                }
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"items: held flags: {e}");
        }
    }

    /// <summary>A raiser can be used on a living member whose stat is under its cap (the Potion it copies
    /// cannot be used on full HP). Dawn of Souls' battle-only items stay so by their own rows (menu function
    /// 0); FF1 PR's own Eye Drops and Echo Grass work from the menu as in FF1 PR.</summary>
    private static void CanUsePostfix(int contentId, int targetId, ref bool __result)
    {
        try
        {
            if (!raisers.TryGetValue(contentId, out Raiser? r))
            {
                return;
            }
            OwnedCharacterData? m = Member(targetId);
            __result = m != null && Raises(m, r);
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"items: can use: {e}");
        }
    }

    private static OwnedCharacterData? Member(int id)
    {
        var members = UserDataManager.Instance()?._OwnedCharacterList_k__BackingField;
        if (members == null)
        {
            return null;
        }
        foreach (OwnedCharacterData m in members)
        {
            if (m.Id == id)
            {
                return m;
            }
        }
        return null;
    }

    /// <summary>A member's own max charges at a spell level, before Soma Drops and equipment.</summary>
    private static int OwnCharges(PlayerCharacterParameter p, int level)
    {
        var start = p.BaseMaxMpCountList;
        var grown = p.AddtionalMaxMpCountList;
        return (start != null && start.ContainsKey(level) ? start[level] : 0)
            + (grown != null && grown.ContainsKey(level) ? grown[level] : 0);
    }

    private static bool AnyChargeBelowCap(PlayerCharacterParameter p)
    {
        for (int level = 1; level <= SpellLevels; level++)
        {
            if (OwnCharges(p, level) + Rules.SomaCharges(p.AddtionalMaxMp) < Rules.ChargeCap)
            {
                return true;
            }
        }
        return false;
    }

    /// <summary>The member's own stat without equipment, which is what Dawn of Souls' caps count: the class's
    /// start (Base) and what was gained since (Addtional, the game's spelling).</summary>
    private static int Own(PlayerCharacterParameter p, string stat) => stat switch
    {
        "max_hp" => p.BaseMaxHp + p.AddtionalMaxHp,
        "power" => p.BasePower + p.AddtionalPower,
        "vitality" => p.BaseVitality + p.AddtionalVitality,
        "intelligence" => p.BaseIntelligence + p.AddtionalIntelligence,
        "agility" => p.BaseAgility + p.AddtionalAgility,
        "luck" => p.BaseLuck + p.AddtionalLuck,
        _ => 0,
    };

    private static int Cap(string stat) => stat == "max_hp" ? Rules.MaxHp : Rules.StatCap;

    /// <summary>Whether a raiser does anything for this member: neither fallen nor stone (Dawn of Souls: status &amp; 3,
    /// ROM 0x08030E12, 0x08030F68), and the stat under its cap.</summary>
    private static bool Raises(OwnedCharacterData m, Raiser r)
    {
        var p = m.Parameter;
        if (p == null || OutOfAction(m))
        {
            return false;
        }
        return r.Stat == "charges" ? AnyChargeBelowCap(p) : Own(p, r.Stat) < Cap(r.Stat);
    }

    /// <summary>Soma Drops drunk, on top of the member's own charges and before the Sage's Mitre's tenth.</summary>
    private static void SomaPostfix(PlayerCharacterParameter __instance, AbilityLevelType levelType, ref int __result)
    {
        try
        {
            int added = __instance.AddtionalMaxMp;
            if (added > 0)
            {
                __result = Rules.WithSoma(__result, OwnCharges(__instance, (int)levelType), added);
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"items: soma: {e}");
        }
    }

    private static bool UsePrefix(OwnedItemClient __instance, int contentId, Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppStructArray<int> targetIds)
    {
        if (!raisers.TryGetValue(contentId, out Raiser? r))
        {
            return true;
        }
        try
        {
            // the live records: GetOwnedCharactersClone hands out copies
            var members = UserDataManager.Instance()?._OwnedCharacterList_k__BackingField;
            if (members == null || targetIds == null)
            {
                return false;
            }
            bool used = false;
            foreach (int id in targetIds)
            {
                foreach (OwnedCharacterData m in members)
                {
                    if (m.Id == id && Raises(m, r))
                    {
                        Raise(m, r);
                        used = true;
                    }
                }
            }
            if (used)
            {
                __instance.RemoveOwnedItem(contentId, 1); // refused: the item stays, as on Dawn of Souls
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"items: raise: {e}");
        }
        return false;
    }

    // Feyhome's tricksters (Dawn of Souls' party status 2 and 3): the script asks, here it is done
    private static int hpTo1Flag = -1, mpTo0Flag = -1;

    /// <summary>Fallen or turned to stone: Dawn of Souls' party status passes such a member by (ROM 0x0805E5D2, 0x0805E602).</summary>
    private static bool OutOfAction(OwnedCharacterData m)
    {
        var ids = new List<int>();
        var conditions = m.Parameter.CurrentConditionList;
        for (int i = 0; conditions != null && i < conditions.Count; i++)
        {
            ids.Add(conditions[i]?.Id ?? 0);
        }
        return Rules.OutOfAction(m.Parameter.CurrentHP, ids);
    }

    private static void DrainTick()
    {
        if (Loading.Now || UnityEngine.Time.frameCount % 10 != 0 || Last.Interpreter.DataStorage.Instance == null)
        {
            return;
        }
        try
        {
            var s = Last.Interpreter.DataStorage.Instance;
            bool hp = hpTo1Flag >= 0 && s.Get(Last.Interpreter.DataStorage.Category.kScenarioFlag1, hpTo1Flag) != 0;
            bool mp = mpTo0Flag >= 0 && s.Get(Last.Interpreter.DataStorage.Category.kScenarioFlag1, mpTo0Flag) != 0;
            if (!hp && !mp)
            {
                return;
            }
            var members = UserDataManager.Instance()?._OwnedCharacterList_k__BackingField;
            if (members == null)
            {
                return;
            }
            foreach (OwnedCharacterData m in members)
            {
                var p = m.Parameter;
                if (OutOfAction(m))
                {
                    continue;
                }
                if (hp)
                {
                    p.CurrentHP = 1;
                }
                if (mp)
                {
                    for (int level = 1; level <= SpellLevels; level++)
                    {
                        p.CurrentMpCountList[level] = 0;
                    }
                }
            }
            if (hp)
            {
                ModStorage.Set(s, Last.Interpreter.DataStorage.Category.kScenarioFlag1, hpTo1Flag, 0);
            }
            if (mp)
            {
                ModStorage.Set(s, Last.Interpreter.DataStorage.Category.kScenarioFlag1, mpTo0Flag, 0);
            }
            Plugin.Log.LogInfo($"items: the party's {(hp ? "HP to 1" : "")}{(mp ? " MP to 0" : "")}");
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"items: drain: {e}");
        }
    }

    /// <summary>
    /// The gain goes where FF1 PR puts a level's (StatusUpProvider.Execution) and its own unused permanent-raise
    /// item function's (OwnedCharacterClient.AddParameter): the Addtional values. A save holds only those; the
    /// Base values are read from character_status again at every load. A class change touches neither.
    /// The charges are the exception: a level sets most classes' added charges to its table's row and holds the
    /// Knight's and Ninja's to 4, so a Soma Drop is kept as Dawn of Souls' own +5 max MP, a saved value that
    /// FF1 PR does not use (it has no MAX_MP), and counted by <see cref="SomaPostfix"/>.
    /// </summary>
    private static void Raise(OwnedCharacterData m, Raiser r)
    {
        var p = m.Parameter;
        int n = r.Plus ? Rules.PlusAmount(random.Next) : r.Amount;
        if (r.Stat == "charges")
        {
            p.AddtionalMaxMp += n * Rules.MpPerCharge;
            Plugin.Log.LogInfo($"items: {m.Name} charges +{n}, {Rules.SomaCharges(p.AddtionalMaxMp)} from Soma Drops in all");
            return;
        }
        n = Rules.RaiseWithin(Own(p, r.Stat), n, Cap(r.Stat));
        switch (r.Stat)
        {
            case "max_hp":
                p.AddtionalMaxHp += n;
                break;
            case "power":
                p.AddtionalPower += n;
                break;
            case "vitality":
                p.AddtionalVitality += n;
                break;
            case "intelligence":
                p.AddtionalIntelligence += n;
                break;
            case "agility":
                p.AddtionalAgility += n;
                break;
            case "luck":
                p.AddtionalLuck += n;
                break;
        }
        Plugin.Log.LogInfo($"items: {m.Name} {r.Stat} +{n}, now {Own(p, r.Stat)}");
    }
}
