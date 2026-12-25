using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace SoulOfChaos.Core;

/// <summary>
/// Which copy of the game this is, from what lies in its folder. Only for the log: nothing in the mod asks which
/// shop it is, each part asks for the thing it needs. (steam_api64.dll says nothing: the Xbox app's copy has it too.)
/// </summary>
public static class GameCopy
{
    private static readonly string[] XboxFiles = { "MicrosoftGame.Config", "appxmanifest.xml", "gamelaunchhelper.exe" };
    private const string XboxInterop = "BepInEx/interop/XGamingRuntime.dll";
    private const string SteamApps = "steamapps", SteamCommon = "common";

    public static string Describe(string gameFolder)
    {
        string? sign = XboxFiles.Append(XboxInterop).FirstOrDefault(f => File.Exists(Path.Combine(gameFolder, f)));
        if (sign != null)
        {
            return $"Xbox app copy ({Path.GetFileName(sign)} is there)";
        }
        string[] folders = gameFolder.Split('\\', '/');
        int apps = Array.FindIndex(folders, f => f.Equals(SteamApps, StringComparison.OrdinalIgnoreCase));
        if (apps >= 0 && apps + 1 < folders.Length && folders[apps + 1].Equals(SteamCommon, StringComparison.OrdinalIgnoreCase))
        {
            return $"Steam copy (in {SteamApps}/{SteamCommon})";
        }
        return "unknown copy (none of the Xbox app's files, not in a Steam library)";
    }

    /// <summary>The size of a game file, which tells one build of the game from another.</summary>
    public static string Size(string gameFolder, string file)
    {
        var info = new FileInfo(Path.Combine(gameFolder, file));
        return $"{info.Name} {(info.Exists ? $"{info.Length} bytes" : "not found")}";
    }
}

/// <summary>
/// The game's text is in one asset group, named <c>message_xbox</c> in the Xbox app's copy and <c>message</c> in Steam's.
/// The build writes the mod's lines for the group of the copy it was built from.
/// </summary>
public static class TextGroups
{
    private static readonly string[] Known = { "message_xbox", "message" };
    private const string BundlePart = "_assets_all";

    /// <param name="Fits">False when the mod has no text at all for this copy: it was built from the other one.</param>
    public readonly record struct Verdict(bool Fits, string Line);

    /// <param name="inGame">Whether the game has a group; asked only for the two text groups.</param>
    public static Verdict Judge(Func<string, bool> inGame, ICollection<string> inMod)
    {
        string[] game = Known.Where(inGame).ToArray(), mod = Known.Where(inMod.Contains).ToArray();
        string line = $"text group: the game has {List(game)}, the mod has {List(mod)}";
        // a game that names neither is one this mod does not know: nothing to compare with
        return new Verdict(game.Length == 0 || game.Any(mod.Contains), line);
    }

    /// <summary>Whether <paramref name="bundleFolder"/> holds a group: Steam's copy has a hash in the bundles' names
    /// (&lt;group&gt;_assets_all_&lt;hash&gt;.bundle), the Xbox app's has none.</summary>
    public static bool HasBundle(string bundleFolder, string group) => Directory.Exists(bundleFolder)
        && Directory.EnumerateFiles(bundleFolder, $"{group}{BundlePart}*.bundle")
            .Any(f => Path.GetFileName(f)[(group.Length + BundlePart.Length)..] is { } rest && rest[0] is '.' or '_');

    private static string List(string[] groups) => groups.Length == 0 ? "none" : string.Join(" and ", groups);
}
