using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using HarmonyLib;
using Last.Interpreter;
using Last.Management;
using Last.Map;
using SoulOfChaos.Core;

namespace SoulOfChaos;

/// <summary>
/// Dark Bahamut's dragon trial on Lifespring 0xA4 (scripts/soc_trial.py builds the map's side): when
/// he first speaks this visit the quota is rolled (a row of three kinds, a row of their counts, as Dawn
/// of Souls' 0x8A does, once a visit) and his line written from its template; while the party is on
/// the floor the "quota met" flag is kept from the dragons beaten (one flag each); asked again, his line
/// lists what remains. Data: visits.json's "trial".
/// </summary>
internal static class Trial
{
    private sealed class Data
    {
        public int Map;
        public int[][] KindRows = Array.Empty<int[]>();
        public int[][] CountRows = Array.Empty<int[]>();
        public string[] KindNames = Array.Empty<string>();
        public int PerKind, FlagFirst, Dragons, DoneFlag, RolledFlag, Stage1Flag, KindVar, CountVar;
        public string AskKey = "", LeftKey = "";
        public Dictionary<string, string> Templates = new();
    }

    private static Data? data;
    private static readonly Random random = new();

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, "visits.json");
        if (!File.Exists(path))
        {
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            if (doc.RootElement.TryGetProperty("picks", out JsonElement ps))
            {
                foreach (JsonElement pk in ps.EnumerateArray())
                {
                    picks[pk.GetProperty("map").GetInt32()] = pk.GetProperty("flags").EnumerateArray().Select(e => e.GetInt32()).ToArray();
                }
            }
            if (doc.RootElement.TryGetProperty("trial", out JsonElement t))
            {
                Load(t);
            }
        }
        if (data != null)
        {
            harmony.Patch(
                AccessTools.Method(typeof(MessageManager), nameof(MessageManager.GetMessage)),
                prefix: new HarmonyMethod(typeof(Trial), nameof(TextPrefix))
            );
            Plugin.Log.LogInfo($"trial: Dark Bahamut's dragon trial on map {data.Map}");
        }
        if (data != null || picks.Count > 0)
        {
            // the "quota met" flag kept current on the floor (a beaten dragon's flag is set by its
            // after-battle script, and Bahamut may be spoken to without a step in between); the picks
            harmony.Patch(
                AccessTools.Method(typeof(FieldMap), nameof(FieldMap.LateUpdate)),
                postfix: new HarmonyMethod(typeof(Trial), nameof(Tick))
            );
        }
        Plugin.Log.LogInfo($"trial: {picks.Count} floors pick their working stairs");
    }

    // Dawn of Souls' 0xAC (Lifespring 0xA1): on a fresh arrival one of the floor's flags is set at
    // random, and only that stairs works. The floor's flags are cleared by its map script on a fresh
    // arrival; while the party is on the floor and none is set, one is.
    private static readonly Dictionary<int, int[]> picks = new();

    private static void Pick(int map)
    {
        if (!picks.TryGetValue(map, out int[]? flags) || flags.Any(f => Flag(f) != 0))
        {
            return;
        }
        int chosen = flags[random.Next(flags.Length)];
        ModStorage.Set(DataStorage.Instance, DataStorage.Category.kScenarioFlag1, chosen, 1);
        Plugin.Log.LogInfo($"trial: map {map}: stairs of flag {chosen} work this visit");
    }

    private static void Load(JsonElement t)
    {
        {
            int[][] Rows(string name) => t.GetProperty(name).EnumerateArray()
                .Select(r => r.EnumerateArray().Select(e => e.GetInt32()).ToArray()).ToArray();
            data = new Data
            {
                Map = t.GetProperty("map").GetInt32(),
                KindRows = Rows("kind_rows"),
                CountRows = Rows("count_rows"),
                KindNames = t.GetProperty("kind_names").EnumerateArray().Select(e => e.GetString() ?? "").ToArray(),
                PerKind = t.GetProperty("per_kind").GetInt32(),
                FlagFirst = t.GetProperty("dragon_flag_first").GetInt32(),
                Dragons = t.GetProperty("dragons").GetInt32(),
                DoneFlag = t.GetProperty("done_flag").GetInt32(),
                RolledFlag = t.GetProperty("rolled_flag").GetInt32(),
                Stage1Flag = t.GetProperty("stage_1_flag").GetInt32(),
                KindVar = t.GetProperty("vars")[0].GetInt32(),
                CountVar = t.GetProperty("vars")[1].GetInt32(),
                AskKey = t.GetProperty("ask_key").GetString() ?? "",
                LeftKey = t.GetProperty("left_key").GetString() ?? "",
                Templates = t.GetProperty("templates").EnumerateObject().ToDictionary(p => p.Name, p => p.Value.GetString() ?? ""),
            };
        }
    }

    private static int Flag(int n) => DataStorage.Instance.Get(DataStorage.Category.kScenarioFlag1, n);

    private static int Var(int n) => DataStorage.Instance.Get(DataStorage.Category.kScenarioVariable, n);

    /// <summary>The quota rolled this visit (kinds, counts), or null before Bahamut has named it.
    /// The rows are kept as row + 1, so 0 means not rolled.</summary>
    private static (int[] Kinds, int[] Counts)? Quota()
    {
        int k = Var(data!.KindVar) - 1, c = Var(data.CountVar) - 1;
        if (k < 0 || c < 0 || k >= data.KindRows.Length || c >= data.CountRows.Length)
        {
            return null;
        }
        return (data.KindRows[k], data.CountRows[c]);
    }

    private static int[] Remaining((int[] Kinds, int[] Counts) quota)
    {
        var left = new int[quota.Kinds.Length];
        for (int i = 0; i < left.Length; i++)
        {
            int beaten = 0;
            for (int n = quota.Kinds[i] * data!.PerKind; n < (quota.Kinds[i] + 1) * data.PerKind; n++)
            {
                beaten += Flag(data.FlagFirst + n);
            }
            left[i] = Math.Max(0, quota.Counts[i] - beaten);
        }
        return left;
    }

    private const int TickFrames = 10;

    private static void Tick()
    {
        if (Loading.Now || UnityEngine.Time.frameCount % TickFrames != 0 || DataStorage.Instance == null)
        {
            return;
        }
        try
        {
            Pick(UserDataManager.Instance()?.CurrentMapId ?? -1);
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"trial: pick: {e}");
        }
        if (data != null)
        {
            Update();
        }
    }

    /// <summary>On the trial's floor: the "quota met" flag.</summary>
    private static void Update()
    {
        try
        {
            if (data == null || DataStorage.Instance == null || (UserDataManager.Instance()?.CurrentMapId ?? -1) != data.Map)
            {
                return;
            }
            var quota = Quota();
            bool met = quota != null && Remaining(quota.Value).All(n => n == 0);
            ModStorage.Set(DataStorage.Instance, DataStorage.Category.kScenarioFlag1, data.DoneFlag, met ? 1 : 0);
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"trial: update: {e}");
        }
    }

    /// <summary>The quota this visit, rolled now if Bahamut has not named it yet (Dawn of Souls rolls it on
    /// entering the floor, so it always has one when he speaks; here a save from an older build or a cleared
    /// variable can leave none).</summary>
    private static (int[] Kinds, int[] Counts) EnsureQuota()
    {
        if (Flag(data!.RolledFlag) == 0 || Quota() == null)
        {
            ModStorage.Set(DataStorage.Instance, DataStorage.Category.kScenarioFlag1, data.RolledFlag, 1);
            ModStorage.Set(DataStorage.Instance, DataStorage.Category.kScenarioVariable, data.KindVar, random.Next(data.KindRows.Length) + 1);
            ModStorage.Set(DataStorage.Instance, DataStorage.Category.kScenarioVariable, data.CountVar, random.Next(data.CountRows.Length) + 1);
        }
        return Quota()!.Value;
    }

    /// <summary>Bahamut's two lines, written into the game's text just before it reads them. Whatever the
    /// state, a placeholder never reaches the screen: with no quota one is rolled, with none left the
    /// line is his first, and if anything fails the template's placeholder lines are taken out.</summary>
    private static void TextPrefix(MessageManager __instance, string key)
    {
        if (data == null || key == null || (key != data.AskKey && key != data.LeftKey))
        {
            return;
        }
        Il2CppSystem.Collections.Generic.Dictionary<string, string>? text = null;
        try
        {
            text = __instance.GetMessageDictionary();
            var q = EnsureQuota();
            var quota = q.Kinds.Select((k, i) => (Name(__instance, k), q.Counts[i])).ToList();
            if (key == data.AskKey)
            {
                text[key] = TrialText.Fill(text[data.Templates["ask"]], quota);
                Plugin.Log.LogInfo($"trial: quota {string.Join(", ", quota.Select(x => $"{x.Item1} {x.Item2}"))}");
            }
            else
            {
                text[key] = TrialText.LeftLine(
                    text[data.Templates["left_3"]], text[data.Templates["left_2"]], text[data.Templates["left_1"]],
                    text[data.Templates["ask"]], quota, Remaining(q));
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"trial: text: {e}");
            try
            {
                if (text != null && text.ContainsKey(key))
                {
                    text[key] = TrialText.WithoutPlaceholders(text[key]);
                }
            }
            catch (Exception e2)
            {
                Plugin.Log.LogError($"trial: text fallback: {e2}");
            }
        }
    }

    private static string Name(MessageManager m, int kind) => m.GetMessage(data!.KindNames[kind]) ?? "";
}
