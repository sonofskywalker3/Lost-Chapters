using System;
using System.Collections.Generic;
using System.IO;

namespace SoulOfChaos.Core;

/// <summary>
/// Where the mod's files are, and how Magicite is shown them. For every file that any mod lists,
/// Magicite 2.2.0 looks in each mod's "group" folder for that address, and merges or takes what it finds: with this
/// plugin missing, another mod that lists the same table would have brought in Soul of Chaos's copy of it.
/// So all the mod's groups are one folder further down, where Magicite does not look, and only this plugin,
/// once it has handed over the mod's lists, has Magicite look there.
/// </summary>
public static class ModFolder
{
    public const string Mod = "SoulOfChaos";
    public const string Files = "plugin-files";

    /// <summary>In the mod's files: the item table for a game that does not take a spell from Casts.cs. An item whose
    /// spell does damage would stop the battle for good there, so in this table it cannot be used in battle.</summary>
    public const string WithoutCasts = "without-casts";

    /// <summary>The folder of the mod's files for a mod folder in Magicite's; null when it is not there.</summary>
    public static string? FilesIn(string importDirectory)
    {
        string files = Path.Combine(importDirectory, Mod, Files);
        return Directory.Exists(files) ? files : null;
    }

    /// <summary>Magicite's mod folders in its own order, with the mod's files' folder in the mod folder's place.
    /// Of two rows with one id Magicite keeps the later folder's, so the table without casts comes after every mod's.</summary>
    public static string[] WithFiles(string[] mods, Func<bool> casts)
    {
        var folders = new List<string>();
        string? last = null;
        foreach (string mod in mods)
        {
            string files = Path.Combine(mod, Files);
            bool own = string.Equals(Path.GetFileName(mod), Mod, StringComparison.OrdinalIgnoreCase) && Directory.Exists(files);
            folders.Add(own ? files : mod);
            string without = Path.Combine(files, WithoutCasts);
            if (own && Directory.Exists(without) && !casts())
            {
                last = without;
            }
        }
        if (last != null)
        {
            folders.Add(last);
        }
        return folders.ToArray();
    }
}
