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
    // Dawn of Souls refuses a raiser at 99 (999 for max HP) and on a fallen member (ROM 0x08030BF4)
    private const int StatCap = 99, HpCap = 999, ChargeCap = 9, SpellLevels = 8;
    private const int KoCondition = 4, StoneCondition = 10; // condition.csv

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
            // key items (the event items are) sit in their own list; the rest in the bag
            var keyItems = new HashSet<int>();
            foreach (OwnedItemData k in user.GetImportantOwnedItemsClone())
            {
                if (k.Count > 0)
                {
                    keyItems.Add(k.ContentId);
                }
            }
            foreach (var (flag, content) in held)
            {
                int has = keyItems.Contains(content) || (user.SearchOwnedItem(content)?.Count ?? 0) > 0 ? 1 : 0;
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

    private static bool AnyChargeBelowCap(Last.Data.PlayerCharacterParameter p)
    {
        var max = p.BaseMaxMpCountList;
        if (max == null)
        {
            return false;
        }
        for (int level = 1; level <= SpellLevels; level++)
        {
            if (!max.ContainsKey(level) || max[level] < ChargeCap)
            {
                return true;
            }
        }
        return false;
    }

    /// <summary>Whether a raiser does anything for this member: alive, and the stat under its cap.</summary>
    private static bool Raises(OwnedCharacterData m, Raiser r)
    {
        var p = m.Parameter;
        if (p == null || p.CurrentHP <= 0)
        {
            return false;
        }
        return r.Stat switch
        {
            "max_hp" => p.BaseMaxHp < HpCap,
            "charges" => AnyChargeBelowCap(p),
            "power" => p.BasePower < StatCap,
            "vitality" => p.BaseVitality < StatCap,
            "intelligence" => p.BaseIntelligence < StatCap,
            "agility" => p.BaseAgility < StatCap,
            "luck" => p.BaseLuck < StatCap,
            _ => true,
        };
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
        var conditions = m.Parameter.CurrentConditionList;
        for (int i = 0; i < conditions.Count; i++)
        {
            if (conditions[i]?.Id is KoCondition or StoneCondition)
            {
                return true;
            }
        }
        return m.Parameter.CurrentHP <= 0;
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

    private static void Raise(OwnedCharacterData m, Raiser r)
    {
        var p = m.Parameter;
        int n = r.Plus ? Rules.PlusAmount(random.Next) : r.Amount;
        switch (r.Stat)
        {
            case "max_hp":
                p.BaseMaxHp = Math.Min(HpCap, p.BaseMaxHp + n);
                break;
            case "charges":
                for (int level = 1; level <= SpellLevels; level++)
                {
                    p.BaseMaxMpCountList[level] = Math.Min(ChargeCap, p.BaseMaxMpCountList[level] + n);
                }
                break;
            case "power":
                p.BasePower = Math.Min(StatCap, p.BasePower + n);
                break;
            case "vitality":
                p.BaseVitality = Math.Min(StatCap, p.BaseVitality + n);
                break;
            case "intelligence":
                p.BaseIntelligence = Math.Min(StatCap, p.BaseIntelligence + n);
                break;
            case "agility":
                p.BaseAgility = Math.Min(StatCap, p.BaseAgility + n);
                break;
            case "luck":
                p.BaseLuck = Math.Min(StatCap, p.BaseLuck + n);
                break;
        }
        Plugin.Log.LogInfo($"items: {m.Name} {r.Stat} +{n}");
    }
}
