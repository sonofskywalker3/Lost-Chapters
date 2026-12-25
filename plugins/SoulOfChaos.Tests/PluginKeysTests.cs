using System;
using System.Collections.Generic;
using System.IO;
using SoulOfChaos.Core;
using Xunit;

namespace SoulOfChaos.Tests;

public sealed class PluginKeysTests : IDisposable
{
    private readonly string mod = Directory.CreateTempSubdirectory("soc-keys").FullName;

    public void Dispose() => Directory.Delete(mod, true);

    private void Put(string group, string folder, string json)
    {
        string dir = Path.Combine(mod, group, folder);
        Directory.CreateDirectory(dir);
        File.WriteAllText(Path.Combine(dir, PluginKeys.File), json);
    }

    [Fact]
    public void ReadsEachGroupsListAndLeavesMagicitesOwnFolderAlone()
    {
        Put("Map_10010", PluginKeys.Folder, "{\"keys\":[\"package\",\"a\"],\"values\":[\"Assets/package\",\"Assets/a\"]}");
        Put("master", "keys", "{\"keys\":[\"item\"],\"values\":[\"Assets/item\"]}");
        Directory.CreateDirectory(Path.Combine(mod, "pictures"));

        var groups = PluginKeys.Read(mod);

        Assert.Equal(new[] { "map_10010" }, groups.Keys);
        Assert.Equal(
            new[] { KeyValuePair.Create("package", "Assets/package"), KeyValuePair.Create("a", "Assets/a") },
            groups["map_10010"]);
    }

    [Fact]
    public void NamesTheListedFilesThatAreNotThere()
    {
        Put("map_x", PluginKeys.Folder, "{\"keys\":[\"a\",\"b\",\"c\"],\"values\":[\"Assets/a\",\"Assets/b\",\"Gone/c\"]}");
        Directory.CreateDirectory(Path.Combine(mod, "map_x", "Assets"));
        File.WriteAllText(Path.Combine(mod, "map_x", "Assets", "a.json"), "{}");

        Assert.Equal(new[] { "map_x: Assets/b", "map_x: Gone/c" }, PluginKeys.Missing(mod, PluginKeys.Read(mod)));
    }

    [Fact]
    public void NamesTheFilesOfTheBuildThatAreNotThere()
    {
        Directory.CreateDirectory(Path.Combine(mod, "backgrounds"));
        File.WriteAllText(Path.Combine(mod, "backgrounds", "a.png"), "");
        Assert.Equal(new[] { PluginKeys.FileList }, PluginKeys.Files(mod).Missing);

        File.WriteAllText(
            Path.Combine(mod, PluginKeys.FileList),
            "[\"backgrounds/a.png\",\"backgrounds/b.png\",\"map_x/plugin-keys/soulofchaos.json\"]");

        var (listed, missing) = PluginKeys.Files(mod);
        Assert.Equal(3, listed);
        Assert.Equal(new[] { "backgrounds/b.png", "map_x/plugin-keys/soulofchaos.json" }, missing);
    }

    [Fact]
    public void RefusesAListWhoseHalvesDiffer()
    {
        Put("master", PluginKeys.Folder, "{\"keys\":[\"item\",\"x\"],\"values\":[\"Assets/item\"]}");

        Assert.Throws<InvalidDataException>(() => PluginKeys.Read(mod));
    }
}
