using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using HarmonyLib;
using Last.Interpreter;
using Last.Management;

namespace SoulOfChaos;

/// <summary>
/// Dawn of Souls' Right / Left choice (its yes-or-no command with mode bit 0: the beavers'
/// question). FF1 PR's choice window writes its Yes and No labels once, when it is made
/// (<c>MessageSelectController.Initialize</c> calls <c>SetContentData</c>; read in its code), and shows
/// the same window for every choice. So each time it is shown (<c>Show</c>, keyboard and touch
/// layouts) its two labels read the event's words while the translated event holds the flag
/// visits.json names (<c>right_left.flag</c>), and Yes / No otherwise.
/// </summary>
internal static class Choices
{
    private const string DataFile = "visits.json";
    private static int flag = -1;
    private static readonly Dictionary<string, string> words = new(StringComparer.Ordinal);

    internal static void Install(Harmony harmony, string modFolder)
    {
        string path = Path.Combine(modFolder, DataFile);
        if (!File.Exists(path))
        {
            return;
        }
        using (JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path)))
        {
            if (!doc.RootElement.TryGetProperty("right_left", out JsonElement rl))
            {
                return;
            }
            flag = rl.GetProperty("flag").GetInt32();
            foreach (JsonProperty w in rl.GetProperty("words").EnumerateObject())
            {
                words[w.Name] = w.Value.GetString() ?? "";
            }
        }
        foreach (Type t in new[] { typeof(Last.UI.KeyInput.MessageSelectContentController), typeof(Last.UI.Touch.MessageSelectContentController) })
        {
            harmony.Patch(
                AccessTools.Method(t, "SetContentData"),
                prefix: new HarmonyMethod(typeof(Choices), nameof(LabelPrefix))
            );
        }
        harmony.Patch(
            AccessTools.Method(typeof(Last.Message.MessageSelectWindowManager), nameof(Last.Message.MessageSelectWindowManager.Play)),
            postfix: new HarmonyMethod(typeof(Choices), nameof(PlayPostfix))
        );
        Plugin.Log.LogInfo("choices: Right / Left where Dawn of Souls offers them");
    }

    private const string WindowName = "message_select";

    /// <summary>A choice is shown: its labels read the event's words while the flag is set, the
    /// game's Yes / No otherwise (the window is reused for every choice).</summary>
    private static void PlayPostfix()
    {
        try
        {
            var mm = MessageManager.Instance;
            if (flag < 0 || mm == null)
            {
                return;
            }
            bool on = DataStorage.Instance?.Get(DataStorage.Category.kScenarioFlag1, flag) == 1;
            var swap = new Dictionary<string, string>(StringComparer.Ordinal);
            foreach (var (key, word) in words)
            {
                string system = mm.GetMessage(key, true);
                if (on)
                {
                    swap[system] = word;
                }
                else
                {
                    swap[word] = system;
                }
            }
            int n = 0;
            foreach (UnityEngine.UI.Text t in UnityEngine.Resources.FindObjectsOfTypeAll<UnityEngine.UI.Text>())
            {
                if (t != null && t.text != null && swap.TryGetValue(t.text, out string? text) && Under(t.transform, WindowName))
                {
                    t.text = text;
                    n++;
                }
            }
            if (on)
            {
                Plugin.Log.LogInfo($"choices: {n} labels read Right / Left");
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"choices: {e}");
        }
    }

    private static bool Under(UnityEngine.Transform t, string part)
    {
        for (var p = t; p != null; p = p.parent)
        {
            if (p.name.Contains(part, StringComparison.Ordinal))
            {
                return true;
            }
        }
        return false;
    }

    private static void LabelPrefix(ref string message)
    {
        try
        {
            bool on = flag >= 0 && DataStorage.Instance?.Get(DataStorage.Category.kScenarioFlag1, flag) == 1;
            var mm = MessageManager.Instance;
            if (!on || message == null || mm == null)
            {
                return;
            }
            foreach (var (key, word) in words)
            {
                if (message == mm.GetMessage(key, true))
                {
                    message = word;
                    return;
                }
            }
        }
        catch (Exception e)
        {
            Plugin.Log.LogError($"choices: {e}");
        }
    }
}
