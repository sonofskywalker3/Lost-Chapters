using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text.Json;
using SoulOfChaos.Core;
using Xunit;

namespace SoulOfChaos.Tests;

public sealed class PackTests : IDisposable
{
    private const string Group = "mn_ff1_s143", Body = "a/S143_C00", Shadow = "a/S143_Shadow", Table = "master/party.csv";
    private readonly string root = Directory.CreateTempSubdirectory("soc-packs").FullName;
    private readonly string mod, pack;

    public PackTests()
    {
        mod = Path.Combine(root, "SoulOfChaos", "plugin-files");
        pack = Path.Combine(root, "A Pack");
        Write(mod, $"{Group}/{Body}.png", Png(114, 1));
        Write(mod, $"{Group}/{Shadow}.png", Png(114, 2));
        Write(mod, "packs/no-shadow/114x120.png", Png(114, 3));
        Write(mod, "packs/pictures.json", JsonSerializer.Serialize(new[]
        {
            new
            {
                group = Group, body = Body, body_sha256 = Sha(Png(114, 1)),
                shadow = Shadow, shadow_sha256 = Sha(Png(114, 2)), empty = "packs/no-shadow/114x120.png",
            },
        }));
        Write(mod, "packs/edge.json", JsonSerializer.Serialize(
            new { group = Group, body = Body, width = 112, table = Table, lines = new[] { "7,20143,-26" } }));
        Write(mod, Table, "id,monster,x\n6,1,0\n7,20143,-26\n");
        Write(mod, "packs/groups.json", """
            {"first": 20000, "columns": ["weak", "ill"], "monsters": {"20066": ["20014", "0"], "20067": ["20015", "20004"]}}
            """);
    }

    public void Dispose() => Directory.Delete(root, true);

    private static byte[] Png(int width, byte what) =>
        new byte[] { 0x89, (byte)'P', (byte)'N', (byte)'G', 13, 10, 26, 10, 0, 0, 0, 13, (byte)'I', (byte)'H', (byte)'D', (byte)'R', 0, 0, 0, (byte)width, what };

    private static string Sha(byte[] data) => Convert.ToHexString(SHA256.HashData(data)).ToLowerInvariant();

    private static void Write(string folder, string name, byte[] data)
    {
        string path = Path.Combine(folder, name);
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        File.WriteAllBytes(path, data);
    }

    private static void Write(string folder, string name, string text) => Write(folder, name, System.Text.Encoding.UTF8.GetBytes(text));

    private string? InUse(string address) =>
        new[] { pack, mod }.Select(f => Path.Combine(f, Group, address + ".png")).FirstOrDefault(File.Exists);

    [Theory]
    [InlineData(false, false, 0, false)] // nothing of another's
    [InlineData(true, false, 1, true)] // the shadow is drawn into it, as 0.1.5's was
    [InlineData(true, true, 1, false)] // it has its own
    [InlineData(false, true, 0, false)] // the mod's monster with another's shadow
    public void AMonstersPictureThatCameWithoutAShadowGetsNone(bool body, bool shadow, int replaced, bool empty)
    {
        if (body)
        {
            Write(pack, $"{Group}/{Body}.png", Png(112, 9));
        }
        if (shadow)
        {
            Write(pack, $"{Group}/{Shadow}.png", Png(112, 8));
        }
        PackPictures.Found found = PackPictures.Shadows(mod, InUse);
        Assert.Equal(replaced, found.Replaced);
        Assert.Equal(empty ? new[] { Shadow } : Array.Empty<string>(), found.Empty.Keys);
        Assert.All(found.Empty.Values, file => Assert.Equal(Png(114, 3), File.ReadAllBytes(file)));
    }

    [Fact]
    public void APictureCopiedOverTheModsFileIsAnothersToo()
    {
        Write(mod, $"{Group}/{Body}.png", Png(114, 9));
        Assert.Equal(new[] { Shadow }, PackPictures.Shadows(mod, InUse).Empty.Keys);
        Write(mod, $"{Group}/{Shadow}.png", Png(114, 8));
        Assert.Empty(PackPictures.Shadows(mod, InUse).Empty);
    }

    [Theory]
    [InlineData(0, "7,20143,-26", false)] // the mod's own picture
    [InlineData(112, "7,20143,-26", true)] // as wide as Dawn of Souls'
    [InlineData(232, "7,20143,-26", false)] // one that reaches past the edge
    [InlineData(112, "7,20143,-40", false)] // the pack has placed it itself
    public void ATrainWithoutAColumnToSpareStandsOneFurtherLeft(int width, string row, bool moved)
    {
        if (width > 0)
        {
            Write(pack, $"{Group}/{Body}.png", Png(width, 9));
        }
        Write(mod, Table, $"id,monster,x\r\n{row}\r\n");
        string[] folders = { pack, mod, Path.Combine(root, "Z") };
        string edge = Path.Combine(mod, "packs", "edge");
        Assert.Equal(moved ? new[] { pack, mod, edge, folders[2] } : folders, PackPictures.WithEdge(folders, mod));
        // as Magicite names them in the game, where Unity's half of the path has the other slashes
        string[] unitys = folders.Select(f => f.Replace(Path.DirectorySeparatorChar, '/')).ToArray();
        Assert.Equal(moved ? 4 : 3, PackPictures.WithEdge(unitys, mod).Length);
    }

    [Fact]
    public void TheWidthIsThatOfThePictureMagiciteTakes()
    {
        // a first folder with only the lines that say how it is placed: Magicite then takes the last picture there is
        Write(pack, $"{Group}/{Body}.spritedata", "");
        string last = Path.Combine(root, "Z");
        Write(last, $"{Group}/{Body}.png", Png(112, 9));
        Assert.Equal(4, PackPictures.WithEdge(new[] { pack, mod, last }, mod).Length);
        Write(pack, $"{Group}/{Body}.png", Png(50, 9));
        Assert.Equal(3, PackPictures.WithEdge(new[] { pack, mod, last }, mod).Length);
    }

    [Fact]
    public void TheFoldersAreLookedAtOnceForEachFilling()
    {
        int looks = 0;
        var once = new FoldersOnce(asked => { looks++; return asked.Append("edge").ToArray(); });
        Assert.Equal(new[] { "A", "edge" }, once.For(new[] { "A" }, out bool first));
        Assert.Equal(new[] { "A", "edge" }, once.For(new[] { "A" }, out bool second));
        Assert.Equal((true, false, 1), (first, second, looks));
        once.For(new[] { "A", "B" }, out bool others);
        once.Forget();
        once.For(new[] { "A", "B" }, out bool anew);
        Assert.Equal((true, true, 3), (others, anew, looks));
        // a look that fails says so once; the folders then stay as they were asked for
        var fails = new FoldersOnce(_ => throw new IOException());
        Assert.Throws<IOException>(() => fails.For(new[] { "A" }, out _));
        Assert.Equal(new[] { "A" }, fails.For(new[] { "A" }, out _));
    }

    private const string Stands = """
        {"rule": {"feet": 5, "solid": 128, "units": 5, "short": 2, "above": 3, "nose": 3, "nose_up": 20},
         "bosses": [{"monster": 20143, "body": "BODY", "body_sha256": "SHA", "shadow": "SHADOW", "hangs": false,
                     "front": false, "free": 2, "hand": [45, -30], "places": [[7, 8, 45, -20]]}]}
        """;
    private const string Places = "id,monster8,monster8_x_position,monster8_y_position";

    /// <summary>40 wide and 60 high: the boss from (10, 10) to before (30, feet), a nose from column 30 to 35 at row 25.</summary>
    private static Alpha Boss(int feet)
    {
        var of = new byte[40 * 60];
        for (int y = 10; y < feet; y++)
        {
            for (int x = 10; x < (y == 25 ? 35 : 30); x++)
            {
                of[y * 40 + x] = 255;
            }
        }
        return new Alpha(40, 60, of);
    }

    /// <summary>A shadow in the rows before <paramref name="low"/>; 0: an empty picture.</summary>
    private static Alpha Dark(int low) => new(40, 60, Enumerable.Range(0, 40 * 60).Select(n => (byte)(n / 40 == low - 1 ? 255 : 0)).ToArray());

    private PackStands.Done Stand(string told, Alpha body, Alpha shadow, Dictionary<string, string> hands, Dictionary<string, string> places, string rect = "[0,0,40,60]")
    {
        Write(mod, "packs/stands.json", told.Replace("BODY", Body).Replace("SHADOW", Shadow).Replace("SHA", Sha(Png(114, 1))));
        Write(pack, $"{Group}/{Body}.spritedata", $"Rect = {rect}\r\nPivot = [0.5,0]\r\nPixelsPerUnit = 1\r\n");
        return PackStands.PutRight(mod, InUse, file => file.EndsWith("C00.png") ? body : shadow,
            new MergedTable("id,name,cursor_x_position,cursor_y_position", hands), new MergedTable(Places, places));
    }

    [Theory]
    [InlineData(40, 42, 15)] // the feet 5 rows above the lower edge
    [InlineData(40, 42, 15, "[0, 0, 40.0, 60.0]")] // numbers in another form
    [InlineData(40, 50, 10)] // the shadow at the edge first
    [InlineData(40, 0, 18)] // no shadow of its own, it may be drawn in: as low as the build's
    [InlineData(58, 59, 0)] // never higher
    public void ABossInAnothersPictureStandsOnTheGround(int feet, int shadow, int down, string rect = "[0,0,40,60]")
    {
        Write(pack, $"{Group}/{Body}.png", Png(40, 9));
        var hands = new Dictionary<string, string> { ["20143"] = "N,45,-30", ["5"] = "M,45,-30" };
        var places = new Dictionary<string, string> { ["7"] = "20143,45,-20", ["8"] = "5,45,-20" };
        PackStands.Done done = Stand(Stands, Boss(feet), Dark(shadow), hands, places, rect);
        int row = (10 + feet) / 2 - 3;
        Assert.Equal(new[] { new PackStands.Stand(20143, down, 50, (30 - 3 - row) * 5) }, done.Stands);
        Assert.Equal(new[] { $"N,50,{(27 - row) * 5}", "M,45,-30" }, hands.Values);
        Assert.Equal(new[] { $"20143,45,{-20 - down}", "5,45,-20" }, places.Values);
    }

    [Fact]
    public void ANumberIsWrittenAsTheGameReadsItInEveryRegion()
    {
        CultureInfo before = CultureInfo.CurrentCulture;
        var region = (CultureInfo)CultureInfo.InvariantCulture.Clone();
        region.NumberFormat.NegativeSign = "\u2212"; // as some regions have it
        var rows = new Dictionary<string, string> { ["7"] = "5,-20" };
        var table = new MergedTable("id,monster,y", rows);
        try
        {
            CultureInfo.CurrentCulture = region;
            Assert.Equal(new[] { 5, -20 }, table.Numbers("7", "monster", "y"));
            table.Put("7", "y", -35);
        }
        finally
        {
            CultureInfo.CurrentCulture = before;
        }
        Assert.Equal("5,-35", rows["7"]);
    }

    [Fact]
    public void OneThatHangsStaysAndTheHandBeforeANoseIsPastIt()
    {
        Write(pack, $"{Group}/{Body}.png", Png(40, 9));
        var hands = new Dictionary<string, string> { ["20143"] = "N,45,-30" };
        var places = new Dictionary<string, string> { ["7"] = "20143,44,-20" }; // a column left of the build's: the mod's own doing
        string told = Stands.Replace("\"hangs\": false", "\"hangs\": true").Replace("\"front\": false", "\"front\": true");
        PackStands.Done done = Stand(told, Boss(45), Dark(0), hands, places);
        Assert.Equal(new[] { new PackStands.Stand(20143, 0, (35 + 3 + 2) * 5, (27 - 25) * 5) }, done.Stands);
        Assert.Equal("20143,44,-20", places["7"]);
    }

    [Theory]
    [InlineData("N,0,0", "20143,45,-20", false, true)] // its own hand
    [InlineData("N,45,-30", "20143,45,-30", true, false)] // its own place
    [InlineData("N,45,-30", "20143,44,-20", true, false)]
    [InlineData("N,0,0", "20143,0,0", false, false)]
    public void ATableAPackBroughtKeepsItsNumbers(string hand, string place, bool handPut, bool placePut)
    {
        Write(pack, $"{Group}/{Body}.png", Png(40, 9));
        var hands = new Dictionary<string, string> { ["20143"] = hand };
        var places = new Dictionary<string, string> { ["7"] = place };
        PackStands.Done done = Stand(Stands, Boss(40), Dark(0), hands, places);
        Assert.Equal((handPut, placePut), (done.Hands, done.Places));
        Assert.Equal((handPut, placePut), (hands["20143"] != hand, places["7"] != place));
    }

    [Theory]
    [InlineData(false, "[0,0,40,60]")] // the build's own picture
    [InlineData(true, "[0,0,40,50]")] // a part of a picture
    public void NothingIsPutRightForThese(bool anothers, string rect)
    {
        if (anothers)
        {
            Write(pack, $"{Group}/{Body}.png", Png(40, 9));
        }
        var hands = new Dictionary<string, string> { ["20143"] = "N,45,-30" };
        var places = new Dictionary<string, string> { ["7"] = "20143,45,-20" };
        Assert.Empty(Stand(Stands, Boss(40), Dark(0), hands, places, rect).Stands);
        Assert.Equal(("N,45,-30", "20143,45,-20"), (hands["20143"], places["7"]));
    }

    [Fact]
    public void AnOlderTablesGroupsAreTheBuildsAgainAndNothingElse()
    {
        var rows = new Dictionary<string, string>
        {
            ["5"] = "20016,20003,1",
            ["20066"] = "20015,7,35", // 7: one of the game's own groups, chosen by somebody
            ["20067"] = "20016,20003,-40",
        };
        Assert.Equal(2, PackGroups.PutRight(mod, "id,weak,ill,hand", rows));
        Assert.Equal(new[] { "20016,20003,1", "20014,7,35", "20015,20004,-40" }, rows.Values);
        Assert.Equal(0, PackGroups.PutRight(mod, "id,weak,ill,hand", rows));
        Assert.Equal(0, PackGroups.PutRight(mod, "id,other", rows));
    }
}
