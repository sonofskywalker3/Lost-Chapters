using System;
using System.IO;
using System.Linq;
using SoulOfChaos.Core;
using Xunit;

namespace SoulOfChaos.Tests;

public sealed class ModFolderTests : IDisposable
{
    private readonly string magicite = Directory.CreateTempSubdirectory("soc-folder").FullName;

    public void Dispose() => Directory.Delete(magicite, true);

    [Fact]
    public void OnlyTheModsOwnFolderIsLookedThroughOneFolderFurtherDown()
    {
        // another mod may have a folder of that name for reasons of its own
        string[] mods = { "Another", ModFolder.Mod, "Third" };
        foreach (string mod in mods)
        {
            Directory.CreateDirectory(Path.Combine(magicite, mod, ModFolder.Files, "master"));
        }
        string[] full = mods.Select(m => Path.Combine(magicite, m)).ToArray();

        string own = Path.Combine(full[1], ModFolder.Files);
        Assert.Equal(new[] { full[0], own, full[2] }, ModFolder.WithFiles(full, () => false)); // no such table
        Directory.CreateDirectory(Path.Combine(own, ModFolder.WithoutCasts));
        Assert.Equal(new[] { full[0], own, full[2] }, ModFolder.WithFiles(full, () => true));
        // the last folder's rows count: another mod's table does not undo it
        Assert.Equal(new[] { full[0], own, full[2], Path.Combine(own, ModFolder.WithoutCasts) }, ModFolder.WithFiles(full, () => false));
        Assert.Equal(Path.Combine(full[1], ModFolder.Files), ModFolder.FilesIn(magicite));
    }

    [Fact]
    public void AnOlderBuildsFolderIsNotTaken()
    {
        string old = Path.Combine(magicite, ModFolder.Mod);
        Directory.CreateDirectory(Path.Combine(old, "master"));

        Assert.Null(ModFolder.FilesIn(magicite));
        Assert.Equal(new[] { old }, ModFolder.WithFiles(new[] { old }, () => false));
    }

    [Theory]
    [InlineData("XboxGames/FINAL FANTASY/Content", "MicrosoftGame.Config", "Xbox app copy")]
    [InlineData("WindowsApps/39EA002F", "BepInEx/interop/XGamingRuntime.dll", "Xbox app copy")]
    [InlineData("SteamLibrary/steamapps/common/FINAL FANTASY PR", "steam_api64.dll", "Steam copy")]
    [InlineData("Games/FF1", "steam_api64.dll", "unknown copy")] // the Xbox app's copy has that file too
    public void TheCopyOfTheGameIsToldByItsFolder(string folder, string file, string copy)
    {
        string game = Path.Combine(magicite, folder);
        string path = Path.Combine(game, file);
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        File.WriteAllText(path, "12345");

        Assert.StartsWith(copy, GameCopy.Describe(game));
        Assert.EndsWith(" 5 bytes", GameCopy.Size(game, file));
        Assert.EndsWith(" not found", GameCopy.Size(game, "GameAssembly.dll"));
    }

    [Theory]
    [InlineData("message_xbox", "message_xbox", true)]
    [InlineData("message", "message", true)]
    [InlineData("message", "message_xbox", false)]
    [InlineData("message_xbox", "message", false)]
    [InlineData("message", "", false)]
    [InlineData("message message_xbox", "message", true)]
    [InlineData("", "message", true)] // a game that has neither says nothing about the mod
    public void TheModNeedsTextForTheGamesOwnTextGroup(string game, string mod, bool fits)
    {
        Assert.Equal(fits, TextGroups.Judge(game.Split(' ').Contains, mod.Split(' ')).Fits);
    }

    [Theory]
    [InlineData("message_xbox_assets_all.bundle", "message_xbox")]
    [InlineData("message_assets_all_0123456789abcdef0123456789abcdef.bundle", "message")]
    [InlineData("common_message_assets_all_0123456789abcdef0123456789abcdef.bundle", "")]
    [InlineData("message_assets_allother.bundle", "")]
    public void ABundleIsKnownWithAndWithoutSteamsHash(string file, string group)
    {
        Assert.False(TextGroups.HasBundle(Path.Combine(magicite, "none"), "message"));
        File.WriteAllText(Path.Combine(magicite, file), "");
        Assert.Equal(group, string.Join(",", new[] { "message_xbox", "message" }.Where(g => TextGroups.HasBundle(magicite, g))));
    }

    [Fact]
    public void ProblemsOfTheLoadersOwnLogAreReadWithTheirLines()
    {
        var log = new StringReader("[Info   :   BepInEx] Loading [Magicite 2.2.0]\n[Error  : Magicite Loader] bad\n  at X\n\n"
            + "[Warning: Magicite Loader] so so\n  at Y\n[Fatal  :   BepInEx] worse\n");
        Assert.Equal(new[] { "[Error  : Magicite Loader] bad\n  at X", "[Fatal  :   BepInEx] worse" }, EarlierLog.Problems(log));
    }

    private static readonly DateTime Noon = new(2026, 12, 24, 12, 0, 0);

    private string LogText => File.ReadAllText(Path.Combine(magicite, PlayerLog.FileName));

    private PlayerLog OpenLog(Func<string, string>? clean = null) => PlayerLog.Open(magicite, clean ?? (s => s), () => Noon);

    [Fact]
    public void TheLogHoldsThisLaunchAndTheTwoBefore()
    {
        for (int launch = 1; launch <= PlayerLog.KeptLaunches + 1; launch++)
        {
            PlayerLog log = OpenLog();
            log.Line($"launch {launch}");
            log.Close();
        }

        string[] lines = LogText.Split(Environment.NewLine, StringSplitOptions.RemoveEmptyEntries);
        string mark = $"{PlayerLog.LaunchMark}, 2026-12-24 12:00 =====";
        Assert.Equal(new[] { mark, "12:00:00 launch 2", mark, "12:00:00 launch 3", mark, "12:00:00 launch 4" }, lines);
    }

    [Fact]
    public void EveryLineIsOnDiskAtOnceAndCleaned()
    {
        PlayerLog log = OpenLog(s => s.Replace("secret", "***"));
        log.Problem("a secret\nsecond line");
        using (var reader = new StreamReader(new FileStream(Path.Combine(magicite, PlayerLog.FileName), FileMode.Open, FileAccess.Read, FileShare.ReadWrite)))
        {
            Assert.EndsWith($"12:00:00 PROBLEM a ***{Environment.NewLine}    second line{Environment.NewLine}", reader.ReadToEnd());
        }
        log.Close();
        log.Line("after the end"); // ignored

        OpenLog(s => s.Replace("second", "2nd")).Close(); // what is kept from before is cleaned as well
        Assert.Contains("    2nd line", LogText);
    }

    [Fact]
    public void OrdinaryLinesCannotUseUpTheRoomForProblems()
    {
        PlayerLog log = OpenLog();
        string line = new('x', PlayerLog.LongestEntry * 2);
        for (int i = 0; i < 2 * PlayerLog.LaunchBytes / PlayerLog.LongestEntry; i++)
        {
            log.Line(line);
        }
        log.Problem("the one that matters");
        for (int i = 0; i < 2 * PlayerLog.ProblemBytes / PlayerLog.LongestEntry; i++)
        {
            log.Problem(line);
        }
        log.Close();

        Assert.Contains("the one that matters", LogText);
        Assert.InRange(LogText.Length, PlayerLog.LaunchBytes, PlayerLog.LaunchBytes + PlayerLog.ProblemBytes + 200);
    }

    [Fact]
    public void LinesOfOneKindAreLimitedPerMapAndProblemsPerLaunch()
    {
        var limiter = new LineLimiter();
        int Written(int from, int count, bool problem) =>
            Enumerable.Range(from, count).Count(i => limiter.Take($"cell {i} of {i * 7}", problem) != null);

        Assert.Equal(LineLimiter.Each, Written(0, 50, false));
        Assert.NotNull(limiter.Take("another kind 1", false));
        limiter.NewMap();
        Assert.Equal(LineLimiter.Each, Written(50, 50, false));
        Assert.Equal(LineLimiter.Each + 3, Written(0, 1000, true)); // and the 10th, 100th and 1000th
        limiter.NewMap();
        Assert.Equal(0, Written(0, 50, true));
    }

    [Theory]
    [InlineData(@"at C:\Users\Ann Lee\Documents\My Games\FINAL FANTASY PR\Steam\76561198000000001\x.sav", @"at C:\Users\<user>\Documents\My Games\FINAL FANTASY PR\Steam\<id>\x.sav")]
    [InlineData(@"C:\Users\Ann Lee\OneDrive - Works Ltd\Documents", @"C:\Users\<user>\OneDrive\Documents")]
    [InlineData(@"Z:\home\annie\.steam\steam", @"Z:\home\<user>\.steam\steam")]
    [InlineData("/run/media/annie/card/x", "/run/media/<user>/card/x")]
    [InlineData(@"d:\ann's games\ff\BepInEx\plugins", @"<game>\BepInEx\plugins")]
    [InlineData("D:/Ann's Games/FF/BepInEx", "<game>/BepInEx")]
    [InlineData("container 000900000ABCDEF1_0000000000000000000000006D1B7D3C", "container <id>_<id>")]
    [InlineData("xuid 2533274800000001, ann.lee@example.org on ANN-PC", "xuid <id>, <mail> on <user>")]
    [InlineData("map 956 cell 7,8 at 0x00007FF8AABBCCDD of annual", "map 956 cell 7,8 at 0x00007FF8AABBCCDD of annual")]
    public void ThePlayerIsTakenOutOfALine(string line, string cleaned)
    {
        var privacy = new Privacy(@"D:\Ann's Games\FF\", new[] { "Ann", "ANN-PC", "", null });
        Assert.Equal(cleaned, privacy.Clean(line));
    }
}
